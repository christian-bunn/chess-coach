#!/usr/bin/env python3
"""Check the fundamentals lessons with python-chess and Stockfish, and make the board-vision positions.

The lessons in data/lessons/ are written by hand, so nothing in them is trusted until it's been through here:

- Positions are legal, and every move, piece and square a text mentions is really there ("the knight on f3",
  "Qxd8+"), in the step's position or along the moves it talks about. Every line drawn on a board is true on it:
  the piece it starts from attacks, guards, can reach or looks towards the square it ends on.
- A `move` step's accepted moves are the engine's best (within SAME win%), and every other legal move is at least
  MARGIN win% worse, or at least SAME worse with its own written reply. What the step says it shows (a fork, a pin, a mate in 2, a piece won) is tested on the board
  and along the engine's line. The opponent's replies in a longer step are good ones.
- A `squares` step's answer is exactly what its rule gives.
- A `choice` step's right answer is worked out: from the board, or by comparing the options with the engine. The
  few that can't be (advice, not chess facts) must say so with "written", and are counted in the report.
- Every other claim worth checking is listed under a step's "claims", and tested.

What a step can use is in `board_value` and `Checker.engine_value` (claims and choices) and `shown` (moves).

For every wrong move in every `move` step it also works out what's wrong with it (app/facts.py), so the student
gets a specific reply. Those go in data/lessons/replies.json with a fingerprint of each lesson that passed;
tests/test_lessons.py fails if a lesson has changed since.

Usage, from backend/:
    .venv/bin/python tools/check_lessons.py            check everything, and write replies.json if it all passes
    .venv/bin/python tools/check_lessons.py forks pins check just these lessons
    .venv/bin/python tools/check_lessons.py --make-pool  play the games and write positions.json for board vision

Engine results are kept in data/lessons/engine-cache.json (git-ignored), so only what's new is analysed.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import vision  # noqa: E402
from app.config import find_stockfish  # noqa: E402
from app.engine import Analysis, Line  # noqa: E402
from app.facts import PIECE_NAMES, Reason, why_bad  # noqa: E402
from app.grading import PIECE_VALUES, grade_move, material_balance, material_change, win_percent  # noqa: E402
from app.lessons import DATA, STEP_TYPES, exchange, fingerprint, line_kind, parse, rule_squares  # noqa: E402

SAME = 4.0  # an accepted move is at most this far (win%) behind the best one
MARGIN = 10.0  # and every other move is at least this far behind it
CHOICE_MARGIN = 5.0  # the right option beats the other options by this much
REPLY_TOLERANCE = 5.0  # the opponent's reply is at most this far behind their best
DEPTH = 18
REPLY_DEPTH = 13
NODES = 2_500_000  # a cap, for the odd position that is slow to search
OPENINGS = DATA.parent / "openings"


# --------------------------------------------------------------------------------- checks that need no engine


def lined_up(board: chess.Board, attacker: str, front: str, back: str) -> str | None:
    """"pin" if the piece in front is worth less than the one behind it, "skewer" if it's worth as much or more."""
    a, f, b = map(chess.parse_square, (attacker, front, back))
    between = [s for s in chess.SquareSet(chess.between(a, b)) if board.piece_at(s)]
    if f not in board.attacks(a) or between != [f] or board.piece_at(b) is None:
        return None
    worth = {**PIECE_VALUES, chess.KING: 100}
    return "pin" if worth[board.piece_type_at(b)] > worth[board.piece_type_at(f)] else "skewer"


def board_value(expr: str, board: chess.Board) -> Any:
    """What a claim comes to on the board. Raises KeyError for one that needs the engine (or doesn't exist)."""
    name, _, rest = expr.partition(":")
    after = None
    if name in ("exchange", "check", "mate", "stalemate", "legal"):
        try:
            move = board.parse_san(rest)
        except ValueError:
            return False if name == "legal" else None
        after = board.copy(stack=False)
        after.push(move)
    return {
        "count": lambda: len(rule_squares(rest, board)),
        "squares": lambda: rule_squares(rest, board),
        "material": lambda: material_balance(board, chess.WHITE),
        "pinned": lambda: board.is_pinned(board.color_at(chess.parse_square(rest)), chess.parse_square(rest)),
        "guarded": lambda: bool(board.attackers(board.color_at(chess.parse_square(rest)), chess.parse_square(rest))),
        "lined_up": lambda: lined_up(board, *rest.split(",")),  # lined_up:g4,f3,d1
        "shade": lambda: vision.shade(chess.parse_square(rest)),
        "in_check": lambda: board.is_check(),
        "is_mate": lambda: board.is_checkmate(),
        "exchange": lambda: exchange(board, move),
        "check": after and after.is_check,
        "mate": after and after.is_checkmate,
        "stalemate": after and after.is_stalemate,
        "legal": lambda: True,
    }[name]()


SAN = re.compile(r"(?<![\w-])(O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][18]=[QRBN])([+#]?)(?![\w-])")
PIECE = "pawn|knight|bishop|rook|queen|king"
PIECE_ON = re.compile(rf"\b(?:(White's|Black's|[Yy]our|[Tt]heir)\s+(?:\w+\s+)?)?({PIECE}) (?:on|at) ([a-h][1-8])\b")
SQUARE_PIECE = re.compile(rf"\b(?:(White's|Black's|[Yy]our|[Tt]heir)\s+)?([a-h][1-8])[ -]({PIECE})\b")


def text_problems(text: str, boards: list[chess.Board], student: chess.Color) -> list[str]:
    """Moves and pieces a text mentions that aren't there. `boards`: the positions it's about, the main one last.
    A move that is legal in one of them adds the position after it, so a text can walk down a line."""
    boards, found = [b.copy(stack=False) for b in boards], []
    # A threat ("you threaten Qxg7#") is a move for the side whose turn it isn't: tried last.
    waiting = []
    for b in boards:
        if not b.is_check() and not b.is_game_over():
            passed = b.copy(stack=False)
            passed.push(chess.Move.null())
            waiting.append(passed)
    boards = waiting + boards
    whose = {"white's": chess.WHITE, "black's": chess.BLACK, "your": student, "their": not student}
    for match in SAN.finditer(text):
        wrong = f"{match[0]!r} isn't legal anywhere in the step"
        for b in reversed(boards):
            try:
                move = b.parse_san(match[1])
            except ValueError:
                continue
            san = b.san(move)
            if (san[-1] if san[-1] in "+#" else "") == match[2]:
                following = b.copy(stack=False)
                following.push(move)
                boards.append(following)
                break
            wrong = f"{match[0]!r} should be {san}"
        else:
            found.append(wrong)
    mentions = [(m[1], m[2], m[3]) for m in PIECE_ON.finditer(text)] + [(m[1], m[3], m[2]) for m in SQUARE_PIECE.finditer(text)]
    for owner, kind, square in mentions:
        color = whose[owner.lower()] if owner else None
        pieces = [b.piece_at(chess.parse_square(square)) for b in boards]
        if not any(p and PIECE_NAMES[p.piece_type] == kind and color in (None, p.color) for p in pieces):
            found.append(f"there's no {(owner + ' ') if owner else ''}{kind} on {square}")
    return found


def _claim_board(board: chess.Board, claim: dict[str, Any]) -> chess.Board:
    b = board.copy(stack=False)
    for san in claim.get("after", []):
        b.push_san(san)
    return b


def _claim_ok(claim: dict[str, Any], value: Any) -> bool:
    if "between" in claim:
        low, high = claim["between"]
        return low <= value <= high
    return type(value) is type(claim["is"]) and value == claim["is"]


def shown(what: str, before: chess.Board, move: chess.Move) -> bool:
    """Whether a move does what its step says, as far as the board alone can tell."""
    name, *args = re.split("[:,]", what)
    after = before.copy(stack=False)
    after.push(move)
    us, squares = before.turn, [chess.parse_square(a) for a in args if re.fullmatch("[a-h][1-8]", a)]

    def value(square: int) -> int:
        kind = after.piece_type_at(square)
        return 100 if kind == chess.KING else PIECE_VALUES.get(kind, 0)

    def theirs(square: int) -> bool:
        return after.color_at(square) == (not us)

    if name == "check":
        return after.is_check()
    if name == "double_check":
        return len(after.checkers()) == 2
    if name == "mate" and args == ["1"]:
        return after.is_checkmate()
    if name == "attacks":
        return all(theirs(s) and s in after.attacks(move.to_square) for s in squares)
    if name == "fork":
        # Two targets or more, each one worth taking: the king, something worth more, or something unguarded.
        mover = value(move.to_square)
        return len(squares) >= 2 and all(
            theirs(s) and s in after.attacks(move.to_square) and (value(s) > mover or not after.attackers(not us, s))
            for s in squares
        )
    if name in ("pin", "skewer"):
        front, back = squares
        line = [s for s in chess.SquareSet(chess.between(move.to_square, back)) if after.piece_at(s)]
        in_line = front in after.attacks(move.to_square) and line == [front] and theirs(front) and theirs(back)
        return in_line and (value(back) > value(front) if name == "pin" else value(front) >= value(back))
    if name == "discovered":
        target = squares[0]
        return theirs(target) and any(
            target in after.attacks(s) and target not in before.attacks(s)
            for s in chess.SquareSet(after.occupied_co[us]) if s != move.to_square
        )
    if name == "guard_gone":
        # The move takes, or drives off, something that guards the square.
        guards = before.attackers(not us, squares[0])
        return move.to_square in guards or any(s in after.attacks(move.to_square) for s in guards)
    raise KeyError(what)


def problems(data: dict[str, Any]) -> list[str]:
    """What's wrong with a lesson that can be found without the engine."""
    found = []
    for key in ("id", "title", "why", "minutes", "takeaway", "steps"):
        if not data.get(key):
            found.append(f"no {key}")
    if found:
        return found
    if not 3 <= data["minutes"] <= 5:
        found.append(f"takes {data['minutes']} minutes")
    if not 5 <= len(data["steps"]) <= 8:
        found.append(f"has {len(data['steps'])} steps")
    reading = sum(s["type"] == "read" for s in data["steps"])
    if reading > 2:
        found.append(f"{reading} steps are only reading")
    for i, step in enumerate(data["steps"]):
        try:
            found += [f"step {i + 1}: {p}" for p in _step_problems(step)]
        except (ValueError, KeyError, AssertionError) as error:
            found.append(f"step {i + 1}: {type(error).__name__}: {error}")
    if not found:
        parse(data)  # the app can read it
    return found


def _step_problems(step: dict[str, Any]) -> list[str]:
    found = []
    if step["type"] not in STEP_TYPES:
        return [f"unknown type {step['type']}"]
    board = chess.Board(step["fen"])
    if not board.is_valid():
        return [f"the position isn't legal: {board.status()!r}"]
    if board.is_game_over() and step["type"] != "read":
        found.append("the game is already over")
    student = {"white": True, "black": False}.get(step.get("side"), board.turn)
    for arrow in step.get("arrows", []):
        if line_kind(board, arrow) is None:
            found.append(f"the arrow {arrow} shows nothing: no piece on {arrow[:2]} attacks, guards, reaches or looks towards {arrow[2:]}")
    for mark in step.get("marks", []):
        chess.parse_square(mark)

    def check_text(text: str, boards: list[chess.Board]) -> None:
        found.extend(text_problems(text, boards, student))

    about = [board]
    if "slips" in step.get("check", {}):  # a question about a whole game can mention any of its moves
        b, game = chess.Board(), []
        for san in step["check"]["slips"]["moves"]:
            game.append(b.copy(stack=False))
            b.push_san(san)
        about = [*game, board]
    for key in ("text", "hint", "right"):
        check_text(step.get(key, ""), about)
    for claim in step.get("claims", []):
        try:
            value = board_value(claim["expr"], _claim_board(board, claim))
        except KeyError:
            continue  # for the engine
        if not _claim_ok(claim, value):
            found.append(f"claim {claim} is {value}")

    if step["type"] == "read" and not step.get("text"):
        found.append("nothing to read")
    if step["type"] == "squares":
        fits = rule_squares(step["rule"], board)
        if sorted(step["answer"]) != sorted(fits):
            found.append(f"{step['rule']} gives {fits}, not {step['answer']}")
        if not fits:
            found.append("nothing to tap")
    if step["type"] != "read" and step["type"] != "move" and not step.get("hint"):
        found.append("no hint")
    if step["type"] == "choice":
        found += _choice_problems(step, board)
        for option in step["options"]:
            after = []
            if "move" in option:
                b = board.copy(stack=False)
                b.push_san(option["move"])
                after = [b]
            check_text(option["text"], about)
            check_text(option["reply"], [*after, *about])
    if step["type"] == "move":
        found += _move_problems(step, board, check_text)
    return found


def _choice_problems(step: dict[str, Any], board: chess.Board) -> list[str]:
    options, check = step["options"], step.get("check")
    if not 2 <= len(options) <= 4 or len({o["text"] for o in options}) != len(options):
        return ["needs 2 to 4 different options"]
    if not isinstance(step["answer"], int) or not all(o.get("reply") for o in options):
        return ["needs an answer, and a reply to every option"]
    if not check:
        return ["the answer isn't checked"]
    right = None
    if "value" in check:
        try:
            value = board_value(check["value"], _claim_board(board, check))
        except KeyError:
            return []  # for the engine
        right = [i for i, o in enumerate(options) if _claim_ok({"is": o["value"]}, value)]
    elif check.get("moves") in ("stalemate", "mate", "check"):
        right = [i for i, o in enumerate(options) if board_value(f"{check['moves']}:{o['move']}", board)]
    elif check.get("moves") == "exchange":
        gains = [board_value(f"exchange:{o['move']}", board) for o in options]
        right = [i for i, gain in enumerate(gains) if gain == max(gains)]
    elif check.get("moves") == "best":
        for option in options:
            board.parse_san(option["move"])
    elif "slips" in check:
        moves, b = check["slips"]["moves"], chess.Board()
        for san in moves:
            b.push_san(san)
        if len(check["slips"]["at"]) != len(options) or b.board_fen() != board.board_fen():
            return ["the game doesn't lead to the position shown, or not every option is a move of it"]
    elif not check.get("written"):
        return [f"unknown check {check}"]
    if right is not None and right != [step["answer"]]:
        return [f"the right answer works out as {right}, not {step['answer']}"]
    return []


def _move_problems(step: dict[str, Any], board: chess.Board, check_text) -> list[str]:
    found = []
    if not step.get("turns"):
        return ["no move to find"]
    b = board.copy(stack=False)
    for n, turn in enumerate(step["turns"]):
        moves = [b.parse_san(san) for san in turn["accept"]]
        for key in ("prompt", "hint", "right"):
            if not turn.get(key):
                found.append(f"move {n + 1} has no {key}")
        for text in (turn["prompt"], turn["hint"]):
            check_text(text, [board, b])
        for san, text in turn.get("wrong", {}).items():
            move = b.parse_san(san)
            if move in moves:
                found.append(f"{san} is both right and wrong")
            after = b.copy(stack=False)
            after.push(move)
            check_text(text, [b, after])
        for what in turn.get("shows", []):
            name = what.partition(":")[0]
            if name != "wins" and not (name == "mate" and what != "mate:1"):
                for move in moves:
                    if not shown(what, b, move):
                        found.append(f"{b.san(move)} doesn't show {what}")
        before = b.copy(stack=False)
        for move in moves[1:]:
            after = before.copy(stack=False)
            after.push(move)
            if turn.get("reply"):
                after.parse_san(turn["reply"])
        b.push(moves[0])
        middle = b.copy(stack=False)
        if turn.get("reply"):
            b.push_san(turn["reply"])
        elif n < len(step["turns"]) - 1:
            found.append(f"move {n + 1} has no reply, but there's another move to find")
        check_text(turn["right"], [before, b, middle] if turn.get("reply") else [before, middle])
    return found


# ------------------------------------------------------------------------------------- checks with the engine


class Checker:
    def __init__(self, cache: Path):
        self.engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
        self.engine.configure({"Threads": 1, "Hash": 128})
        self.name = self.engine.id.get("name", "Stockfish")
        self.path = cache
        self.cache: dict[str, list] = json.loads(cache.read_text()) if cache.is_file() else {}
        self.runs = 0
        self.count: Counter[str] = Counter()
        self.gaps: list[tuple[float, str]] = []  # how far the best other move was behind, for the report

    def close(self) -> None:
        self.save()
        self.engine.quit()

    def save(self) -> None:
        self.path.write_text(json.dumps(self.cache))

    def analyse(self, board: chess.Board, multipv: int = 1, only: chess.Move | None = None, depth: int = DEPTH) -> Analysis:
        """The engine's verdict; `only` looks at a single move."""
        if board.is_checkmate():
            return Analysis(board.turn, chess.engine.Mate(0), ())
        if board.is_game_over():
            return Analysis(board.turn, chess.engine.Cp(0), ())
        key = f"{board.epd()}|{multipv}|{only}|{depth}"
        if key not in self.cache:
            infos = self.engine.analyse(board, chess.engine.Limit(depth=depth, nodes=NODES), multipv=multipv,
                                        root_moves=[only] if only else None)
            scores = [(i["score"].pov(board.turn), [m.uci() for m in i["pv"][:8]]) for i in infos if i.get("pv")]
            self.cache[key] = [[s.score(), s.mate(), pv] for s, pv in scores]
            self.runs += 1
            if self.runs % 300 == 0:
                self.save()
        lines = tuple(
            Line(chess.engine.Mate(mate) if mate is not None else chess.engine.Cp(cp), tuple(map(chess.Move.from_uci, pv)))
            for cp, mate, pv in self.cache[key]
        )
        return Analysis(board.turn, lines[0].score, lines)

    def win(self, board: chess.Board, move: chess.Move) -> float:
        """The mover's win% after a move."""
        after = board.copy(stack=False)
        after.push(move)
        if after.is_checkmate():
            return 100.0
        return win_percent(self.analyse(board, only=move).score)

    def engine_value(self, expr: str, board: chess.Board) -> Any:
        name, _, rest = expr.partition(":")
        score = self.analyse(board).score
        white = win_percent(chess.engine.PovScore(score, board.turn).white())
        if name == "win":  # White's chances, 0 to 100
            return round(white, 1)
        if name == "winner":  # who's clearly better: "white", "black" or "level"
            return "white" if white >= 75 else "black" if white <= 25 else "level" if 40 <= white <= 60 else None
        if name == "mate_in":  # forced, for the side to move
            return score.mate()
        if name == "sound":  # the move keeps (nearly) everything the position had
            return self.win(board, board.parse_san(rest)) >= win_percent(score) - REPLY_TOLERANCE
        if name == "costs":  # win% a move gives away
            return round(win_percent(score) - self.win(board, board.parse_san(rest)), 1)
        if name == "worst":  # worst:e4,d4 names which of these moves gives away the most
            return min(rest.split(","), key=lambda san: self.win(board, board.parse_san(san)))
        raise KeyError(expr)

    def problems(self, data: dict[str, Any]) -> list[str]:
        found = []
        for i, step in enumerate(data["steps"]):
            board = chess.Board(step["fen"])
            self.count[step["type"]] += 1
            where = f"step {i + 1}"
            for claim in step.get("claims", []):
                self.count["claims"] += 1
                b = _claim_board(board, claim)
                try:
                    value = board_value(claim["expr"], b)
                except KeyError:
                    value = self.engine_value(claim["expr"], b)
                if not _claim_ok(claim, value):
                    found.append(f"{where}: claim {claim} is {value}")
            if step["type"] == "choice":
                found += [f"{where}: {p}" for p in self._choice(step, board)]
            if step["type"] == "move":
                found += [f"{where}: {p}" for p in self._moves(step, board, f"{data['id']} {where}")]
        return found

    def _choice(self, step: dict[str, Any], board: chess.Board) -> list[str]:
        check, options, answer = step["check"], step["options"], step["answer"]
        if check.get("written"):
            self.count["choices that are advice"] += 1
            return []
        self.count["choices worked out"] += 1
        if check.get("moves") == "best":
            wins = [self.win(board, board.parse_san(o["move"])) for o in options]
            shown_wins = ", ".join(f"{o['move']} {w:.0f}" for o, w in zip(options, wins))
            others = max(w for i, w in enumerate(wins) if i != answer)
            found = []
            if wins[answer] < others + CHOICE_MARGIN:
                found.append(f"the right option isn't clearly best: {shown_wins}")
            best = win_percent(self.analyse(board).score)
            if wins[answer] < best - REPLY_TOLERANCE:
                found.append(f"the right option isn't a good move: {shown_wins}, and the best move gets {best:.0f}")
            return found
        if "slips" in check:
            # Which of a game's moves gave away the most. `at` is each option's place in the game, from 0.
            b, lost = chess.Board(), []
            for i, san in enumerate(check["slips"]["moves"]):
                if i in check["slips"]["at"]:
                    best = win_percent(self.analyse(b, multipv=min(b.legal_moves.count(), 3)).score)
                    lost.append((i, round(best - self.win(b, b.parse_san(san)), 1)))
                b.push_san(san)
            costs = [dict(lost)[i] for i in check["slips"]["at"]]
            others = max(c for i, c in enumerate(costs) if i != answer)
            return [] if costs[answer] >= others + MARGIN else [f"the moves cost {costs}"]
        if "value" in check:
            b = _claim_board(board, check)
            try:
                board_value(check["value"], b)  # already compared
            except KeyError:
                value = self.engine_value(check["value"], b)
                right = [i for i, o in enumerate(options) if _claim_ok({"is": o["value"]}, value)]
                if right != [answer]:
                    return [f"{check['value']} is {value}, which is option {right}, not {answer}"]
        return []

    def _moves(self, step: dict[str, Any], start: chess.Board, where: str) -> list[str]:
        found, b = [], start.copy(stack=False)
        for n, turn in enumerate(step["turns"]):
            self.count["moves to find"] += 1
            accept = [b.parse_san(san) for san in turn["accept"]]
            written = {b.parse_san(san) for san in turn.get("wrong", {})}
            goal = next((int(w.split(":")[1]) for w in turn.get("shows", []) if w.startswith("mate:")), None)
            found += [f"move {n + 1}: {p}" for p in self._best(b, accept, written, goal, f"{where} move {n + 1}")]
            for what in turn.get("shows", []):
                if what.startswith("wins:"):
                    for move in accept:
                        line = self.analyse(b, only=move).best.pv
                        gain = material_change(b, line, b.turn)
                        if gain < int(what[5:]):
                            found.append(f"move {n + 1}: {b.san(move)} wins {gain} by the engine's line {b.variation_san(line)}")
            for san in turn.get("wrong", {}):
                self.count["written replies to wrong moves"] += 1
            for move in accept:
                after = b.copy(stack=False)
                after.push(move)
                if turn.get("reply"):
                    reply, theirs = after.parse_san(turn["reply"]), self.analyse(after)
                    if self.win(after, reply) < win_percent(theirs.score) - REPLY_TOLERANCE:
                        found.append(f"move {n + 1}: the reply {turn['reply']} isn't a good one; {after.san(theirs.best.move)} is")
                    mate, after_mate = theirs.score.mate(), after.copy(stack=False)
                    after_mate.push(reply)
                    if mate is not None and mate < 0 and goal:
                        longest = self.analyse(after_mate).score.mate()
                        if longest is None or longest < -mate:
                            found.append(f"move {n + 1}: the reply {turn['reply']} doesn't hold out longest")
            b.push(accept[0])
            if turn.get("reply"):
                b.push_san(turn["reply"])
        return found

    def _best(self, board: chess.Board, accept: list[chess.Move], decent: set[chess.Move], goal: int | None,
              where: str) -> list[str]:
        """The accepted moves are the best ones and nothing else comes close, except `decent` moves: those are worse,
        but not by the full margin, and the lesson has to say so itself. For a mate in n, the accepted moves are
        exactly the ones that mate that fast."""
        analysis = self.analyse(board, multipv=min(board.legal_moves.count(), len(accept) + 3))
        wins = {line.move: win_percent(line.score) for line in analysis.lines}
        for move in accept:
            wins.setdefault(move, self.win(board, move))
        best = max(wins.values())
        listing = ", ".join(f"{board.san(m)} {w:.0f}" for m, w in sorted(wins.items(), key=lambda x: -x[1]))
        if goal:
            mating = {line.move for line in analysis.lines if (m := line.score.mate()) is not None and 0 < m <= goal}
            if mating != set(accept):
                return [f"the moves that mate in {goal} are {[board.san(m) for m in mating]} ({listing})"]
            return []
        found = [f"{board.san(m)} isn't as good as the best move ({listing})" for m in accept if wins[m] < best - SAME]
        # A rook instead of a queen on the same square isn't another idea; reply_to deals with it.
        queens = {(m.from_square, m.to_square) for m in accept if m.promotion == chess.QUEEN}
        others = [(w, m) for m, w in wins.items() if m not in accept and (m.from_square, m.to_square) not in queens]
        found += [f"{board.san(m)} is as good as the best move ({listing})" for w, m in others if m in decent and w >= best - SAME]
        others = [(w, m) for w, m in others if m not in decent]
        if others:
            gap = best - max(w for w, _ in others)
            self.gaps.append((round(gap, 1), where))
            if gap < MARGIN:
                found.append(f"other moves are nearly as good ({listing})")
        return found

    # What to say to wrong moves.

    def replies(self, data: dict[str, Any]) -> dict[str, dict[str, list[str | None]]]:
        made = {}
        for i, step in enumerate(data["steps"]):
            b = chess.Board(step["fen"])
            for n, turn in enumerate(step.get("turns", [])):
                accept = [b.parse_san(san) for san in turn["accept"]]
                before = self.analyse(b, multipv=min(b.legal_moves.count(), len(accept) + 3))
                said = {}
                for move in b.legal_moves:
                    if move not in accept:
                        after = b.copy(stack=False)
                        after.push(move)
                        verdict = self.analyse(after, depth=REPLY_DEPTH)
                        answer, text = reply_to(b, move, before, verdict)
                        said[move.uci()] = [answer, text]
                        self.count["replies to wrong moves"] += 1
                made[f"{data['id']}/{i}/{n}"] = said
                b.push(accept[0])
                if turn.get("reply"):
                    b.push_san(turn["reply"])
        return made


def _plain(numbered: str | None) -> str:
    """'12.Nf3 Bxf3' without the move numbers, which mean nothing in a lesson."""
    return re.sub(r"\d+\.+", "", numbered or "")


def reply_to(board: chess.Board, move: chess.Move, before: Analysis, after: Analysis) -> tuple[str | None, str]:
    """What's wrong with a move, in a sentence, from the engine's analysis of the positions around it. With the
    opponent's answer to show (UCI), if that answer is what's wrong with it."""
    grade = grade_move(board, move, before, after)
    line = after.best.pv if after.best else ()
    answer = line[0].uci() if line else None
    san = board.san(move)
    done = board.copy(stack=False)
    done.push(move)
    if move.promotion not in (None, chess.QUEEN) and before.best and before.best.move.promotion == chess.QUEEN \
            and before.best.move.to_square == move.to_square:
        return None, f"Right pawn, right square. But make it a queen, not a {PIECE_NAMES[move.promotion]}: it's worth the most."
    if done.is_stalemate():
        return None, f"{san} is stalemate: your opponent has no legal move and isn't in check, so the game is a draw."
    reason = why_bad(board, move, grade, line)
    text = reason and _what_happens(san, reason)
    if text:
        return answer, text
    if reason and reason.kind == "missed_mate":
        return None, f"There's a checkmate in {reason.amount} here, and {san} lets it go."
    if grade.win_after >= 65:
        return None, f"{san} keeps you ahead, but there's something much stronger."
    if grade.win_after >= 40:
        return None, f"Nothing terrible happens after {san}, but it lets a big chance go."
    return answer, f"{san} doesn't deal with the problem. The arrow shows what your opponent would do next."


def _what_happens(san: str, reason: Reason) -> str | None:
    """How the opponent makes a move look bad; None when the trouble is only what it missed."""
    lead = _plain(reason.lead_in).split()
    reply = " ".join([*lead, _plain(reason.reply)])
    if reason.kind == "allows_mate":
        if reason.amount == 1:
            return f"After {san}, {reply} is checkmate."
        return f"{san} lets your opponent force checkmate in {reason.amount}, starting with {reply}."
    if len(lead) > 2:  # it happens too far down the line to explain in a sentence
        return f"{san} ends up costing you material. The reply to watch for is {lead[0]}."
    if reason.kind == "hung":
        return f"{san} leaves your {reason.piece} on {reason.square} to be taken: {reply}."
    if reason.kind == "ignored":
        return f"Your {reason.piece} on {reason.square} was already under attack, and {san} doesn't help it: {reply}."
    if reason.kind == "defender":
        return f"Your {reason.other} was guarding the {reason.piece} on {reason.square}. After {san}, it can be taken: {reply}."
    if reason.kind == "loses":
        points = f"{reason.amount} point{'' if reason.amount == 1 else 's'} of material"
        return f"{san} costs you about {points}. The reply to watch for is {reply.split()[0]}."
    return None


# ---------------------------------------------------------------------------- the positions for board vision

COMMON = re.compile(
    r"^(Italian Game|Ruy Lopez|Scotch Game|Four Knights|Philidor|Petrov|Sicilian Defense|French Defense|Caro-Kann|"
    r"Scandinavian|Queen's Gambit|Slav Defense|Queen's Pawn Game|King's Indian Defense|Nimzo-Indian|English Opening|"
    r"Vienna Game|Ponziani|Pirc|Bishop's Opening|Three Knights|Indian Defense|Zukertort|Queen's Indian|King's Pawn Game)"
)


def common_openings() -> list[list[str]]:
    rows = (row.split("\t") for f in sorted(OPENINGS.glob("*.tsv")) for row in f.read_text().splitlines()[1:])
    moves = ([t for t in pgn.split() if not t[0].isdigit()] for _, name, pgn in rows if COMMON.match(name))
    return [m for m in moves if 4 <= len(m) <= 10]


def make_pool(seed: int = 7, want: int = 60, seconds: float = 480) -> list[str]:
    """Positions from weakened Stockfish playing itself, a different opening each time, until every drill has at
    least `want` to choose from at every level. Which positions are kept depends only on the seed."""
    rng, started = random.Random(seed), time.monotonic()
    openings = common_openings()
    kept: dict[str, str] = {}  # the pieces alone -> the position
    have: Counter[tuple[str, int]] = Counter()
    slots = [(drill, level) for drill in vision._POSITION_LEVELS for level in range(1, vision.LEVELS + 1)]
    engine = chess.engine.SimpleEngine.popen_uci(find_stockfish())
    engine.configure({"Threads": 1, "Hash": 16})
    games = 0
    try:
        while any(have[s] < want for s in slots) and time.monotonic() - started < seconds:
            games += 1
            board = chess.Board()
            for san in rng.choice(openings):
                board.push_san(san)
            strength = [rng.randint(2, 10), rng.randint(2, 10)]
            taken = 0
            while not board.is_game_over(claim_draw=True) and board.ply() < 110 and taken < 2:
                # UCI skill levels pick between good and less good moves with their own random numbers, so the
                # choice is made here instead, and a seed always gives the same games.
                lines = engine.analyse(board, chess.engine.Limit(nodes=1500), multipv=5, game=games)
                best = win_percent(lines[0]["score"].pov(board.turn))
                slack = 4 * (11 - strength[board.turn])
                near = [i["pv"][0] for i in lines if best - win_percent(i["score"].pov(board.turn)) <= slack]
                board.push(rng.choice(near[: 1 + rng.randrange(3)]))
                if board.ply() < 12 or rng.random() > 0.12 or board.is_game_over():
                    continue
                fits = [s for s in slots if suits(board, *s)]
                pieces = board.board_fen()
                if pieces not in kept and any(have[s] < want for s in fits):
                    kept[pieces] = board.epd()
                    have.update(fits)
                    taken += 1
    finally:
        engine.quit()
    print(f"{len(kept)} positions from {games} games in {time.monotonic() - started:.0f} s")
    for drill in vision._POSITION_LEVELS:
        print(f"  {drill}: " + ", ".join(f"level {n} {have[drill, n]}" for n in range(1, vision.LEVELS + 1)))
    return sorted(kept.values())


def suits(board: chess.Board, drill: str, level: int) -> bool:
    rule = vision._POSITION_LEVELS[drill][level - 1]
    if len(board.piece_map()) > rule.pieces:
        return False
    found = vision._found(drill, board, rule)
    return found is not None and rule.fewest <= len(found) <= rule.most


# ------------------------------------------------------------------------------------------------------ main


def lesson_files() -> list[Path]:
    parts = json.loads((DATA / "order.json").read_text(encoding="utf-8"))["parts"]
    return [DATA / f"{i}.json" for part in parts for i in part["lessons"]]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the fundamentals lessons.")
    parser.add_argument("lessons", nargs="*", help="only these (by id)")
    parser.add_argument("--make-pool", action="store_true", help="make the positions for board vision instead")
    parser.add_argument("--no-replies", action="store_true", help="don't work out what to say to wrong moves")
    args = parser.parse_args()
    if args.make_pool:
        positions = make_pool()
        vision.POOL.write_text(json.dumps({"version": 1, "positions": positions}, indent=0) + "\n", encoding="utf-8")
        return 0

    files = [f for f in lesson_files() if not args.lessons or f.stem in args.lessons]
    out = DATA / "replies.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {"checked": {}, "replies": {}}
    checked = {i: h for i, h in old["checked"].items() if (DATA / f"{i}.json").is_file()}
    replies = {k: v for k, v in old["replies"].items() if k.split("/")[0] in checked}
    checker, bad = Checker(DATA / "engine-cache.json"), 0
    try:
        for file in files:
            data = json.loads(file.read_text(encoding="utf-8"))
            found = problems(data) or checker.problems(data)
            print(f"{file.stem}: {'ok' if not found else ''}", flush=True)
            for problem in found:
                print(f"    {problem}")
            bad += len(found)
            checked.pop(data["id"], None)
            if not found and not args.no_replies:
                replies = {k: v for k, v in replies.items() if k.split("/")[0] != data["id"]} | checker.replies(data)
                checked[data["id"]] = fingerprint(file)
        order = [f.stem for f in lesson_files()]
        if not args.no_replies:
            out.write_text(json.dumps({
                "engine": checker.name, "depth": DEPTH,
                "checked": {i: checked[i] for i in order if i in checked},
                "replies": dict(sorted(replies.items())),
            }, ensure_ascii=False, separators=(",", ":")).replace('},"', '},\n"') + "\n", encoding="utf-8")
        print(f"\n{checker.name}, depth {DEPTH}: {len(files)} lessons, {bad} problems, {checker.runs} positions analysed")
        for what, n in checker.count.most_common():
            print(f"  {n:5} {what}")
        for gap, where in sorted(checker.gaps)[:8]:
            print(f"  next-best move {gap:4.1f} win% behind: {where}")
    finally:
        checker.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
