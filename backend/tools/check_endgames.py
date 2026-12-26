#!/usr/bin/env python3
"""Check the endgame drills and checkmate patterns (data/endgames/) with Stockfish.

For every starting position of a drill:
- it's a legal position with the student to move;
- a deep search agrees that the goal is there: a win is won, a draw is drawn. King and pawn against king is also
  looked up in a table solved here from the rules alone, so those don't rest on the engine at all;
- every legal first move is judged the way the app will judge it, which shows how easy it is to go wrong. Where
  the score is near the line between a win and a draw, a deep search has to come down on the same side as the app;
- the engine plays the drill out against the app's own choice of replies, judged move by move by app/endgames.py,
  and has to reach the goal. Its number of moves shows whether the budget is generous but real.

For every checkmate line: it's legal, it ends in mate, each move of it is a forced mate in no more moves than are
left, and the final position really shows the pattern it's filed under. A "stop" position really has a mate
threatened, and the move given really stops it.

What was found is written to data/endgames/checked.json, which tests/test_endgames.py compares with the content: a
position or budget that has changed since it was checked fails there.

Usage, from backend/ (engine results are cached, so a second run only does what's new):
    .venv/bin/python tools/check_endgames.py                 # everything
    .venv/bin/python tools/check_endgames.py rook philidor   # only these drills or patterns
    .venv/bin/python tools/check_endgames.py --report        # what the last check found
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import find_stockfish  # noqa: E402
from app.endgames import (  # noqa: E402
    DATA, Drill, MatePattern, MatePosition, choose_reply, close_call, judge, judge_mate, load_drills, load_mates,
    outcome, reply_candidates, score_for, starts,
)
from app.engine import Analysis, Line, _position_key  # noqa: E402

CACHE = DATA / "engine-cache"
CHECKED = DATA / "checked.json"

# The app's search (config.Settings), and one to settle what's true. Both are limited by nodes and not by the clock, so
# the results don't depend on what else is running. The app's is held to less than it gets even on a busy computer.
APP = {"depth": 18, "nodes": 400_000, "multipv": 3}
QUICK = {**APP, "multipv": 1}  # the same, when only the score matters
DEEP = {"depth": 40, "nodes": 4_000_000, "multipv": 1}
SHORT = {"depth": 14, "nodes": 1_000_000, "multipv": 1}  # plenty for a mate in a move or two
LONGER = {"depth": 40, "nodes": 1_500_000, "multipv": 1}  # what the app does for a close call
# How the engine plays the student's side. With this few pieces the app's search often can't see the mate yet and
# wanders, so it looks further.
PLAY = {"depth": 30, "nodes": 2_000_000, "multipv": 1}
FEW_PIECES = 5
# How many of the opponent's replies to look into: about what the app has time for.
REPLIES = 4
# A winning budget has to be at least this many times what the engine needed, and at most this many.
GENEROUS, REAL = 1.4, 5.0


def cp(score: chess.engine.Score) -> int:
    return score.score(mate_score=100_000)


class Engine:
    """Stockfish with its results kept on disk, one file for each drill or pattern."""

    def __init__(self, name: str):
        self.path = CACHE / f"{name}.json"
        self.cache: dict[str, list] = json.loads(self.path.read_text()) if self.path.is_file() else {}
        self.engine: chess.engine.SimpleEngine | None = None
        self.saved = time.monotonic()

    def analyse(self, board: chess.Board, depth: int, nodes: int, multipv: int) -> Analysis:
        if board.is_checkmate():
            return Analysis(board.turn, chess.engine.Mate(0), ())
        if board.is_game_over():
            return Analysis(board.turn, chess.engine.Cp(0), ())
        key = f"{depth}/{nodes}/{multipv}|{_position_key(board)}"
        if key not in self.cache:
            if self.engine is None:
                self.engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
                self.engine.configure({"Threads": 1, "Hash": 64})
            infos = self.engine.analyse(board, chess.engine.Limit(depth=depth, nodes=nodes), multipv=multipv)
            self.cache[key] = [
                [info["score"].pov(board.turn).mate(), info["score"].pov(board.turn).score(),
                 [m.uci() for m in info["pv"][:12]]]
                for info in infos if info.get("pv") and "score" in info
            ]
            if time.monotonic() - self.saved > 30:
                self.save()
        lines = tuple(
            Line(chess.engine.Cp(c) if mate is None else chess.engine.Mate(mate),
                 tuple(chess.Move.from_uci(u) for u in pv))
            for mate, c, pv in self.cache[key]
        )
        return Analysis(board.turn, lines[0].score, lines)

    def app(self, board: chess.Board, limits: dict = APP) -> Analysis:
        """What the app goes by: its usual analysis, or a longer look at a close call."""
        found = self.analyse(board, **limits)
        if not close_call(found):
            return found
        longer = self.analyse(board, **LONGER)
        return Analysis(board.turn, longer.score, (*longer.lines, *found.lines[1:]))

    def deep(self, board: chess.Board) -> Analysis:
        return self.analyse(board, **DEEP)

    def save(self) -> None:
        self.saved = time.monotonic()
        CACHE.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(self.cache))

    def close(self) -> None:
        self.save()
        if self.engine is not None:
            self.engine.quit()


# --- King and pawn against king, solved from the rules -----------------------------------------------------------

_KING_MOVES = [list(chess.SquareSet(chess.BB_KING_ATTACKS[s])) for s in chess.SQUARES]


@cache
def _pawn_wins() -> frozenset[tuple[bool, int, int, int]]:
    """Every won position with a white pawn, as (white to move, white king, black king, pawn). It starts from the
    pawns that queen safely and works back until nothing new turns up."""
    near = chess.square_distance
    guards = chess.BB_PAWN_ATTACKS[chess.WHITE]
    won: set[tuple[bool, int, int, int]] = set()
    positions = [
        (wk, bk, p) for p in range(8, 56) for wk in range(64) for bk in range(64)
        if len({wk, bk, p}) == 3 and near(wk, bk) > 1
    ]

    def white_wins(wk: int, bk: int, p: int) -> bool:
        if any(t != p and near(t, bk) > 1 and (False, t, bk, p) in won for t in _KING_MOVES[wk]):
            return True
        ahead = p + 8
        if ahead in (wk, bk):
            return False
        if ahead >= 56:  # it queens, and the king can't take it
            return near(ahead, bk) > 1 or near(ahead, wk) <= 1
        return (False, wk, bk, ahead) in won or (
            p < 16 and ahead + 8 not in (wk, bk) and (False, wk, bk, ahead + 8) in won
        )

    def black_loses(wk: int, bk: int, p: int) -> bool:
        moves = [t for t in _KING_MOVES[bk] if near(t, wk) > 1 and not guards[p] >> t & 1]
        if not moves:
            return bool(guards[p] >> bk & 1)  # in check it's mate; otherwise stalemate
        return all((True, wk, t, p) in won for t in moves)  # (taking the pawn is never in there)

    while True:
        before = len(won)
        won.update((True, *s) for s in positions if (True, *s) not in won
                   and not guards[s[2]] >> s[1] & 1 and white_wins(*s))
        won.update((False, *s) for s in positions if (False, *s) not in won and black_loses(*s))
        if len(won) == before:
            return frozenset(won)


def pawn_ending_won(board: chess.Board) -> bool | None:
    """Whether the side with the pawn wins, for king and pawn against king; None for anything else."""
    if chess.popcount(board.occupied) != 3 or not board.pawns:
        return None
    pawn = chess.lsb(board.pawns)
    if board.color_at(pawn) == chess.BLACK:
        board, pawn = board.mirror(), chess.square_mirror(pawn)
    return (board.turn, board.king(chess.WHITE), board.king(chess.BLACK), pawn) in _pawn_wins()


def check_key_squares() -> tuple[int, int]:
    """The claim in the key squares drill: for a pawn on its 2nd, 3rd or 4th row (not an edge pawn), a king on one
    of the three squares two rows in front wins, whoever moves, unless the pawn can be taken there and then. Returns
    how many positions there are, and how many aren't won."""
    positions = failures = 0
    for pawn in range(8, 32):
        if chess.square_file(pawn) in (0, 7):
            continue
        for wk in (pawn + 15, pawn + 16, pawn + 17):
            for bk in chess.SQUARES:
                if bk in (pawn, wk) or chess.square_distance(wk, bk) <= 1:
                    continue
                for turn in (True, False):
                    if turn and chess.BB_PAWN_ATTACKS[chess.WHITE][pawn] >> bk & 1:
                        continue  # black in check with white to move
                    if not turn and chess.square_distance(bk, pawn) == 1:
                        continue  # the pawn is simply taken (a king two rows ahead of it never guards it)
                    positions += 1
                    failures += (turn, wk, bk, pawn) not in _pawn_wins()
    return positions, failures


# --- What each checkmate pattern looks like ----------------------------------------------------------------------


def _own(board: chess.Board, squares) -> bool:
    """Whether the mated side's own pieces stand on all of `squares`."""
    return all(board.color_at(s) == board.turn for s in squares)


def _around(square: int) -> list[int]:
    return list(chess.SquareSet(chess.BB_KING_ATTACKS[square]))


def _offset(a: int, b: int) -> tuple[int, int]:
    return (abs(chess.square_file(a) - chess.square_file(b)), abs(chess.square_rank(a) - chess.square_rank(b)))


def _guards(board: chess.Board, square: int, piece: chess.PieceType) -> bool:
    return any(board.piece_type_at(s) == piece for s in board.attackers(not board.turn, square))


def _on_edge(square: int) -> bool:
    return chess.square_file(square) in (0, 7) or chess.square_rank(square) in (0, 7)


def _diagonal(a: int, b: int) -> int:
    """1 if two squares on a diagonal rise to the right, -1 if they fall."""
    same = (chess.square_file(a) - chess.square_file(b)) * (chess.square_rank(a) - chess.square_rank(b)) > 0
    return 1 if same else -1


def _back_rank(b: chess.Board, k: int, c: int) -> bool:
    home = 0 if b.turn else 7
    in_front = [s for s in _around(k) if chess.square_rank(s) == (1 if b.turn else 6)]
    return (chess.square_rank(k) == home == chess.square_rank(c)
            and b.piece_type_at(c) in (chess.ROOK, chess.QUEEN) and _own(b, in_front))


def _ladder(b: chess.Board, k: int, c: int) -> bool:
    heavy = b.occupied_co[not b.turn] & (b.rooks | b.queens)
    if not _on_edge(k) or not heavy >> c & 1:
        return False
    for along, line in ((chess.square_rank, chess.BB_RANKS), (chess.square_file, chess.BB_FILES)):
        if along(k) == along(c) and along(k) in (0, 7):
            fence = heavy & line[1 if along(k) == 0 else 6]
            return bool(fence) and chess.square_distance(k, c) > 1
    return False


def _support(b: chess.Board, k: int, c: int) -> bool:
    return (b.piece_type_at(c) == chess.QUEEN and chess.square_distance(k, c) == 1
            and bool(b.attackers(not b.turn, c)))


def _scholars(b: chess.Board, k: int, c: int) -> bool:
    return c == (chess.F2 if b.turn else chess.F7) and k == (chess.E1 if b.turn else chess.E8) and _support(b, k, c)


def _smothered(b: chess.Board, k: int, c: int) -> bool:
    return b.piece_type_at(c) == chess.KNIGHT and _own(b, _around(k))


def _opera(b: chess.Board, k: int, c: int) -> bool:
    return (b.piece_type_at(c) == chess.ROOK and _offset(k, c) == (1, 0) and _guards(b, c, chess.BISHOP)
            and chess.square_rank(k) == (0 if b.turn else 7))


def _anastasia(b: chess.Board, k: int, c: int) -> bool:
    knights = [s for s in b.pieces(chess.KNIGHT, not b.turn) if chess.popcount(
        chess.BB_KNIGHT_ATTACKS[s] & chess.BB_KING_ATTACKS[k]) == 2]
    return (chess.square_file(k) in (0, 7) and chess.square_file(c) == chess.square_file(k)
            and b.piece_type_at(c) in (chess.ROOK, chess.QUEEN) and bool(knights)
            and any(_offset(k, s) == (1, 0) and _own(b, [s]) for s in _around(k)))


def _arabian(b: chess.Board, k: int, c: int) -> bool:
    return (chess.BB_SQUARES[k] & chess.BB_CORNERS != 0 and b.piece_type_at(c) == chess.ROOK
            and sum(_offset(k, c)) == 1 and _guards(b, c, chess.KNIGHT))


def _hook(b: chess.Board, k: int, c: int) -> bool:
    if b.piece_type_at(c) != chess.ROOK or sum(_offset(k, c)) != 1:
        return False
    knights = [s for s in b.attackers(not b.turn, c) if b.piece_type_at(s) == chess.KNIGHT]
    return any(_guards(b, s, chess.PAWN) for s in knights) and any(
        b.piece_type_at(s) == chess.PAWN and _own(b, [s]) for s in _around(k))


def _epaulette(b: chess.Board, k: int, c: int) -> bool:
    across = _offset(k, c)
    beside = [s for s in _around(k) if _offset(k, s) == ((1, 0) if across == (0, 2) else (0, 1))]
    return b.piece_type_at(c) == chess.QUEEN and across in ((0, 2), (2, 0)) and len(beside) == 2 and _own(b, beside)


def _dovetail(b: chess.Board, k: int, c: int) -> bool:
    if b.piece_type_at(c) != chess.QUEEN or _offset(k, c) != (1, 1) or not b.attackers(not b.turn, c):
        return False
    gaps = [s for s in _around(k) if _offset(c, s) in ((1, 2), (2, 1))]
    return len(gaps) == 2 and _own(b, gaps)


def _bishops(b: chess.Board, k: int, c: int, crossing: bool) -> bool:
    others = [s for s in b.pieces(chess.BISHOP, not b.turn) if s != c]
    if b.piece_type_at(c) != chess.BISHOP or len(others) != 1:
        return False
    covered = [s for s in _around(k) if s in b.attacks(others[0])]
    return bool(covered) and (_diagonal(others[0], covered[0]) != _diagonal(c, k)) == crossing


def _legals(b: chess.Board, k: int, c: int) -> bool:
    small = b.occupied_co[not b.turn] & (b.knights | b.bishops)
    return (b.piece_type_at(c) == chess.KNIGHT and k == (chess.E2 if b.turn else chess.E7)
            and chess.popcount(small & (b.attackers_mask(not b.turn, k + 1) | small)) >= 3
            and not b.pieces(chess.QUEEN, not b.turn) and _guards(b, chess.F2 if b.turn else chess.F7, chess.KNIGHT))


SHAPES: dict[str, Callable[[chess.Board, int, int], bool]] = {
    "back-rank": _back_rank, "ladder": _ladder, "support": _support, "scholars": _scholars,
    "smothered": _smothered, "opera": _opera, "anastasia": _anastasia, "arabian": _arabian, "hook": _hook,
    "epaulette": _epaulette, "dovetail": _dovetail,
    "two-bishops": lambda b, k, c: _bishops(b, k, c, crossing=False),
    "bodens": lambda b, k, c: _bishops(b, k, c, crossing=True),
    "legals": _legals,
}


def shows(pattern_id: str, board: chess.Board) -> bool:
    """Whether the checkmate on `board` is the pattern it's called."""
    if not board.is_checkmate():
        return False
    checkers = list(board.checkers())
    return len(checkers) == 1 and SHAPES[pattern_id](board, board.king(board.turn), checkers[0])


# --- Checking ----------------------------------------------------------------------------------------------------


def fingerprint(item: Drill | MatePattern) -> str:
    """Changes when anything that was checked by the engine changes."""
    if isinstance(item, Drill):
        checked = [item.side, item.goal, item.finish, item.turns, item.budget, *item.positions]
    else:
        checked = [[p.fen, p.moves, p.goal] for p in (item.example, *item.practice)]
    return hashlib.sha1(json.dumps(checked).encode()).hexdigest()[:12]


def play_out(engine: Engine, drill: Drill, fen: str) -> tuple[str, int, list[int], list[str]]:
    """The engine plays both sides of a drill, judged as the app judges it. Returns how it ended ("reached:converted"),
    how many moves it took, the student's scores along the way, and the moves."""
    board = chess.Board(fen)
    sans: list[str] = []
    scores: list[int] = []
    analysis = engine.app(board)
    while True:
        before = analysis
        if board.turn == drill.color:
            few = chess.popcount(board.occupied) <= FEW_PIECES
            move = (engine.analyse(board, **PLAY) if few else before).best.move
        else:
            after = {}
            for m in reply_candidates(drill, board, before)[:REPLIES]:
                b = board.copy()
                b.push(m)
                after[m] = engine.app(b)
            move = choose_reply(drill, board, before, after)
        sans.append(board.san(move))
        board.push(move)
        analysis = engine.app(board)
        verdict = judge(drill, board, analysis, before if board.turn != drill.color else None)
        if verdict.status != "on_track":
            return f"{verdict.status}:{verdict.reason}", verdict.moves_made, scores, sans
        scores.append(cp(score_for(analysis, drill.color)))


def check_drill(drill: Drill, engine: Engine, problems: list[str]) -> dict:
    def problem(text: str) -> None:
        problems.append(f"{drill.id}: {text}")

    found = []
    margins: list[int] = []
    for i, fen in enumerate(drill.positions):
        board = chess.Board(fen)
        where = f"position {i} ({fen})"
        if not board.is_valid() or board.is_game_over():
            problem(f"{where} isn't a playable position: {board.status()!r}")
            continue
        if board.turn != drill.color:
            problem(f"{where} has the opponent to move")
            continue

        # Is the goal there?
        deep = engine.deep(board)
        if outcome(board, deep, drill.color) != drill.goal:
            problem(f"{where} is no {drill.goal}: {deep.score} at depth {DEEP['depth']}")
        exact = pawn_ending_won(board)
        if exact is not None and exact != (drill.goal == "win"):
            problem(f"{where} is no {drill.goal} by the table")

        # How the app judges each first move.
        slips = 0
        moves = list(board.legal_moves)
        for move in moves:
            b = board.copy()
            b.push(move)
            analysis = engine.app(b, QUICK)
            unsure = close_call(engine.analyse(b, **QUICK))
            now = outcome(b, analysis, drill.color)
            slips += now != drill.goal
            score = cp(score_for(analysis, drill.color))
            table = pawn_ending_won(b)
            if table is not None and (now == "draw") == table:
                problem(f"{where} {board.san(move)}: the app says {now}, the table disagrees")
            if unsure:
                truth = outcome(b, engine.deep(b), drill.color)
                if truth != now:
                    problem(f"{where} {board.san(move)}: {now} at {score}, but a deep search says {truth}")

        end, made, scores, sans = play_out(engine, drill, fen)
        margins += scores
        if not end.startswith("reached"):
            problem(f"{where} played out as {end} after {made} moves: {' '.join(sans)}")
        found.append({"score": str(deep.score), "slips": slips, "moves": len(moves), "end": end, "took": made,
                      "line": " ".join(sans)})

    if drill.goal == "win" and found:
        most = max(f["took"] for f in found)
        if not GENEROUS * most <= drill.budget <= max(REAL * most, 12):
            problem(f"a budget of {drill.budget} doesn't suit the {most} moves the engine needed")
        if any(chess.popcount(chess.Board(f).pawns) == 0 for f in drill.positions) and drill.budget > 50:
            problem("the fifty-move rule comes before the budget")
    return {
        "positions": found,
        "starts": len(starts(drill)),
        # The nearest the student's score came to the line between a win and a draw while all was well.
        "closest": min(margins, default=None),
    }


def check_mate(pattern: MatePattern, position: MatePosition, engine: Engine, problems: list[str], where: str) -> dict:
    def problem(text: str) -> None:
        problems.append(f"{pattern.id} {where}: {text}")

    board = chess.Board(position.fen)
    if not board.is_valid() or board.is_game_over():
        problem(f"not a playable position: {board.status()!r}")
        return {}
    others = []
    if position.goal == "stop":
        threat = board.copy(stack=False)
        threat.push(chess.Move.null())
        if not any(_mates(threat, m) for m in threat.legal_moves):
            problem("no mate is threatened")
        good = []
        for move in list(board.legal_moves):
            b = board.copy()
            b.push(move)
            if judge_mate(MatePosition(position.fen, (), "stop", ""), b, engine.app(b)).status == "solved":
                good.append((cp(-engine.app(b).score), board.san(move)))
        good.sort(reverse=True)
        chosen = board.san(board.parse_uci(position.moves[0]))
        if chosen not in [san for _, san in good[:3]]:
            problem(f"{chosen} isn't among the best answers: {good[:4]}")
        return {"answers": [san for _, san in good], "all": board.legal_moves.count()}

    left = position.mate_in
    for i, uci in enumerate(position.moves):
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            problem(f"{uci} isn't legal")
            return {}
        if i % 2 == 0:
            mate = engine.analyse(board, **SHORT).score.mate()
            if mate != left:
                problem(f"before {board.san(move)} the engine sees mate in {mate}, not {left}")
            if i == 0:
                for m in list(board.legal_moves):
                    b = board.copy()
                    b.push(m)
                    if m != move and (b.is_checkmate() or left > 1 and -left < (engine.analyse(b, **SHORT).score.mate() or 1) < 0):
                        others.append(board.san(m))
            left -= 1
        board.push(move)
    if not board.is_checkmate():
        problem("the line doesn't end in mate")
    elif not shows(pattern.id, board):
        problem("the mate isn't the pattern it's filed under")
    return {"mate_in": position.mate_in, "also": others}


def _mates(board: chess.Board, move: chess.Move) -> bool:
    b = board.copy(stack=False)
    b.push(move)
    return b.is_checkmate()


def report(checked: dict) -> None:
    print(f"{'drill':22}{'goal':6}{'starts':>7}{'budget':>8}{'engine took':>14}  {'closest':>8}  first moves that let it slip")
    for d in load_drills():
        r = checked["drills"].get(d.id)
        if r is None:
            print(f"{d.id:22}not checked")
            continue
        took = [p["took"] for p in r["positions"]]
        slips = " ".join(f"{p['slips']}/{p['moves']}" for p in r["positions"])
        span = f"{min(took)}-{max(took)}" if took else "-"
        print(f"{d.id:22}{d.goal:6}{r['starts']:>7}{d.budget:>8}{span:>14}  {r['closest'] or 0:>8}  {slips}")
    for p in load_mates():
        r = checked["mates"].get(p.id)
        print(f"{p.id:22}" + ("not checked" if r is None else " | ".join(
            f"mate in {x['mate_in']}" + (f" (also {', '.join(x['also'])})" if x["also"] else "") if "mate_in" in x
            else f"stopped by {len(x.get('answers', []))} of {x.get('all')} moves" for x in r["positions"])))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("only", nargs="*", help="ids of drills or patterns (default: all)")
    parser.add_argument("--report", action="store_true", help="only print what the last check found")
    args = parser.parse_args()
    checked = json.loads(CHECKED.read_text()) if CHECKED.is_file() else {"drills": {}, "mates": {}}
    if args.report:
        report(checked)
        return 0

    problems: list[str] = []
    results: dict[str, dict[str, dict]] = {"drills": {}, "mates": {}}
    if not args.only or "key-squares" in args.only:
        total, failures = check_key_squares()
        print(f"key squares: {total - failures} of {total} positions won by the table")
        if failures:
            problems.append(f"key-squares: {failures} positions with the king on a key square aren't won")
    items = [*(("drills", d) for d in load_drills()), *(("mates", p) for p in load_mates())]
    for kind, item in items:
        if args.only and item.id not in args.only:
            continue
        started, already = time.monotonic(), len(problems)
        engine = Engine(f"{kind}-{item.id}")
        try:
            if kind == "drills":
                found = check_drill(item, engine, problems)
            else:
                named = [("example", item.example), *((f"practice {i}", p) for i, p in enumerate(item.practice))]
                found = {"positions": [check_mate(item, p, engine, problems, name) for name, p in named]}
        finally:
            engine.close()
        new = problems[already:]
        print(f"{item.id}: {'ok' if not new else 'PROBLEMS'} ({time.monotonic() - started:.0f}s)", flush=True)
        for text in new:
            print(f"  {text}", flush=True)
        if not new:
            results[kind][item.id] = {"fingerprint": fingerprint(item), **found}

    # Read it again just before writing, so two runs on different drills can go side by side.
    checked = json.loads(CHECKED.read_text()) if CHECKED.is_file() else {"drills": {}, "mates": {}}
    known = {"drills": {d.id for d in load_drills()}, "mates": {p.id for p in load_mates()}}
    for kind in checked:
        failed = {i.id for k, i in items if k == kind and (not args.only or i.id in args.only)} - results[kind].keys()
        merged = {**checked[kind], **results[kind]}
        checked[kind] = {i: merged[i] for i in sorted(merged) if i in known[kind] and i not in failed}
    CHECKED.write_text(json.dumps(checked, indent=1, ensure_ascii=False) + "\n")
    print()
    report(checked)
    print(f"\n{len(problems)} problems" if problems else "\nEverything holds.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
