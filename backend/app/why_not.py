"""Why not this move? For any legal move in a position: whether it's as good as the engine's, a little worse or
clearly worse, and why, in a few plain sentences.

It's built from the same two things as the puzzle explanations (solution.py), and says nothing they don't show: the
engine's lines for this move and for its own first choice, weighed in one search so that the two compare fairly, and
what the board shows about the moves in them. The reply is the engine's best answer to the move. A piece is said to be
lost only if the line loses it, and a reason why (it was pinned, it was guarding something, it stood in the way) only
if the board shows it.

The sides are called White and Black here, not "you": the analysis board moves for both.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

import chess
import chess.engine

from .engine import Analysis, Line
from .explain import PLURALS
from .facts import PIECE_NAMES
from .grading import GOOD_MAX_LOSS, INACCURACY_MAX_LOSS, PIECE_VALUES, material_balance, numbered_san, win_percent
from .insights import _was_threatened, exchange_gain
from .solution import LONG_MATE, _mine, _moves, _side, _squares
from .tactics import mate_reason, tactic_in

Verdict = Literal["only", "best", "equal", "little", "clear", "still", "lost"]

NOTHING = 2.0  # less than this much of the winning chances between two moves is nothing at all
EVEN = GOOD_MAX_LOSS  # and less than this, too little to call one of them worse
LITTLE = INACCURACY_MAX_LOSS  # up to here a move is a little worse, and from here clearly worse (solution.CLEAR)
WON, LOST = 85.0, 15.0  # winning chances from which a game is as good as won, or lost
SHOWN = 8  # moves of a line to play out; a checkmate is shown to its end if it's no longer than MATE_SHOWN
MATE_SHOWN = 12
READ = 6  # and no more than this many written out in a sentence
# Comparing the two moves: as far as the analysis board's own look at a position, so they don't disagree.
DEPTH = 18
TIME = 2.0


class Engine(Protocol):
    """What this needs of EngineService."""

    async def analyse(self, board: chess.Board) -> Analysis: ...

    async def threat(self, board: chess.Board) -> Line | None: ...

    async def weigh(
        self, board: chess.Board, moves: Sequence[chess.Move] | None = None, depth: int = ..., time: float = ...
    ) -> tuple[Line, ...]: ...


@dataclass(frozen=True)
class Move:
    uci: str
    san: str  # "17...Nxh5"


@dataclass(frozen=True)
class Point:
    """A sentence or two of the answer, and the position it's about."""

    text: str
    line: Literal["asked", "better"]  # which of the two lines the position is in
    at: int  # how many of that line's moves have been played
    squares: tuple[str, ...] = ()  # the ones the text talks about
    arrows: tuple[tuple[str, str], ...] = ()  # what's threatened there, as moves to draw


@dataclass(frozen=True)
class Answer:
    verdict: Verdict
    title: str  # "17.Qh5 is clearly worse"
    points: tuple[Point, ...]
    line: tuple[Move, ...]  # the move, the engine's best answer to it, and what follows
    better: tuple[Move, ...]  # the engine's own first choice, with its line; empty if that's the move asked about


def _played(board: chess.Board, line: Sequence[chess.Move]) -> chess.Board:
    after = board.copy()
    for move in line:
        after.push(move)
    return after


def _shown(board: chess.Board, line: Line) -> tuple[Move, ...]:
    ends = _played(board, line.pv).is_checkmate() and len(line.pv) <= MATE_SHOWN
    probe, moves = board.copy(stack=False), []
    for move in line.pv if ends else line.pv[:SHOWN]:
        moves.append(Move(move.uci(), numbered_san(probe, move)))
        probe.push(move)
    return tuple(moves)


# ------------------------------------------------------------------------------------------- how things stand


def _stands(win: float) -> str:
    """How a side with these winning chances stands, after "is"."""
    if win >= WON:
        return "winning"
    if win >= 65:
        return "clearly better"
    if win >= 56:
        return "a little better"
    if win > 44:
        return "level"
    if win > 35:
        return "a little worse"
    return "clearly worse" if win > LOST else "losing"


def _now(side: str, win: float) -> str:
    return "the game is about level" if _stands(win) == "level" else f"{side} is {_stands(win)}"


def _change(side: str, before: float, after: float) -> str:
    """Where the move leaves things, beside where they'd be after the engine's."""
    if _stands(before) == _stands(after):
        if after >= 56:
            return f"{side} is still {_stands(after)} after it, but by less."
        return "The game is still about level after it." if after > 44 else f"{side} was {_stands(after)} already, and this adds to it."
    if _stands(before) == "level":
        return f"The game was about level, and now {side} is {_stands(after)}."
    return f"{side} was {_stands(before)}, and now {_now(side, after)}."


def _drawn(board: chess.Board) -> str | None:
    """Why the game is a draw in this position, if it is."""
    if board.is_stalemate():
        return f"That's stalemate: {_side(board.turn)} has no legal move and isn't in check, so the game is a draw."
    if board.is_insufficient_material():
        return "After that neither side has enough left to give checkmate, so it's a draw."
    if board.is_repetition(3):
        return "That brings the same position up for the third time, so it's a draw."
    if board.halfmove_clock >= 100:
        return "That makes 50 moves each with nothing taken and no pawn moved, so it's a draw."
    return None


def _ends_in_a_draw(board: chess.Board, line: Line) -> str | None:
    """How the engine's line gets to a draw, if it's one the moves show."""
    score = line.score.score()
    if score is None or abs(score) > 5:
        return None
    probe = board.copy()
    for ply, move in enumerate(line.pv):
        probe.push(move)
        if ply == 0:
            continue  # said by _drawn
        if probe.is_stalemate():
            return f"The engine's line ends with {_side(probe.turn)} in stalemate, which is a draw."
        if probe.is_insufficient_material():
            return "The engine's line ends with too little left for either side to give checkmate, so it's a draw."
        if probe.is_repetition(2):
            return "From there the engine's line brings the same position round again, and that's a draw by repetition."
    return None


# ------------------------------------------------------------------------------------------- what a line costs


def _settled(board: chess.Board, line: Sequence[chess.Move]) -> list[int]:
    """After how many moves of `line` nothing is hanging in the air: the next move takes nothing, nobody is in check,
    and the side to move has nothing to win by taking."""
    probe, found = board.copy(stack=False), []
    for ply, move in enumerate(line, start=1):
        probe.push(move)
        quiet = ply == len(line) or not probe.is_capture(line[ply])
        if quiet and not probe.is_check() and not any(
                exchange_gain(probe, square) for square in chess.SquareSet(probe.occupied_co[not probe.turn])):
            found.append(ply)
    return found


def _lasting(board: chess.Board, line: Sequence[chess.Move], color: chess.Color) -> tuple[int, int]:
    """What `color` gains along `line`, in pawns, and how many moves that takes: at the first settled point after which
    the rest of the line, as far as the engine gives it, undoes no more than a pawn of it. (0, 0) if there isn't one."""
    settled = _settled(board, line)
    if not settled:
        return 0, 0
    start = material_balance(board, color)
    gains = [material_balance(_played(board, line[:ply]), color) - start for ply in settled]
    for i, (ply, gain) in enumerate(zip(settled, gains)):
        # Never won back on the way, either: a pawn that's returned a few moves later wasn't lost for nothing.
        if 2 <= ply <= SHOWN and all(gain * later > 0 and abs(later) >= abs(gain) - 1 for later in gains[i:]):
            return gain, ply
    return 0, 0


def _pieces(counts: Counter[int]) -> str:
    """"a rook and two pawns"."""
    numbers = {2: "two", 3: "three", 4: "four"}
    words = [
        f"a {PIECE_NAMES[kind]}" if n == 1 else f"{numbers.get(n, n)} {PLURALS[PIECE_NAMES[kind]]}"
        for kind, n in sorted(counts.items(), reverse=True) if n > 0
    ]
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else ""


def _traded(board: chess.Board, line: Sequence[chess.Move], color: chess.Color) -> tuple[str, str] | None:
    """What `color` loses and wins along `line`, leaving out what's traded for its own kind: ("a knight", "a pawn").
    None if a pawn becomes a piece on the way, which doesn't fit in so few words."""
    if any(move.promotion for move in line):
        return None
    end = _played(board, line)
    mine, theirs = (
        Counter({kind: len(board.pieces(kind, side)) - len(end.pieces(kind, side)) for kind in PIECE_VALUES})
        for side in (color, not color)
    )
    even = mine & theirs
    mine, theirs = mine - even, theirs - even
    # A knight for a bishop is a trade too, as far as this goes.
    for one, other in ((chess.KNIGHT, chess.BISHOP), (chess.BISHOP, chess.KNIGHT)):
        both = min(mine[one], theirs[other])
        mine[one] -= both
        theirs[other] -= both
    return _pieces(mine), _pieces(theirs)


def _cost(board: chess.Board, line: Sequence[chess.Move], side: str, took: int) -> str | None:
    """What `side` gives up along `line`, and what for: "That's a queen for a pawn." `took`: how many moves of the
    line it is to the capture that costs it. None if that capture says it all."""
    found = _traded(board, line, board.turn)
    if found is None or not found[0]:
        return None
    lost, won = found
    taken = _played(board, line[:took - 1]).piece_type_at(line[took - 1].to_square)
    same = [kind for kind in PIECE_VALUES if taken and PIECE_VALUES[kind] == PIECE_VALUES[taken]]
    if not won and lost in [f"a {PIECE_NAMES[kind]}" for kind in same]:
        return None
    if took == len(line) or (took + 1 == len(line) and not _played(board, line[:took]).is_capture(line[took])):
        return f"That's {lost} for {won}." if won else f"That costs {side} {lost}."
    return f"When the trades are over, {side} has {f'given up {lost} for {won}' if won else f'lost {lost}'}."


# ------------------------------------------------------------------------------------------- what a move does


def _does(
    board: chess.Board, line: Sequence[chess.Move], before: Line | None, after: Line | None, most: int = 2,
    positional: bool = False,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """What the first move of `line` does, as sentences that start with "It": "It takes the pawn on e5. It gives
    check." Empty when there's nothing to point at."""
    # Only the last move before it: solution._mine speaks to the student about the ones before that.
    recent = board.copy(stack=1)
    text, arrows = _mine(recent, tuple(line[:3]), before, after, positional)
    # (A sentence ends at a full stop with a space after it: "Clears the way for 30.Rd8+." has one inside.)
    said = [s for s in re.split(r"(?<=\.) (?=[A-Z])", text) if s and not s.startswith("It leaves")][:most]
    # It can be the first move of a sacrifice, and what it wins is said by the line.
    said = [s.replace(", winning back material", "") for s in said]
    threat = next((s for s in said if s.startswith("Threatens")), "")
    taken_back = len(line) > 1 and board.is_capture(line[0]) and line[1].to_square == line[0].to_square
    if taken_back and not threat.startswith("Threatens checkmate"):
        said = [s for s in said if s != threat]  # what it could do next isn't the point, then
    elif threat and after is not None:
        # "Clears the way for 37.g4" adds nothing to threatening it.
        said = [s for s in said if not (s.startswith(("Clears", "Makes room")) and s.endswith(f".{threat.split()[1].strip(',.')}."))]
    arrows = arrows if any(s.startswith("Threatens") for s in said) else ()
    return " ".join(f"It {s[0].lower()}{s[1:]}" for s in said), arrows


def _pinned_guard(b: chess.Board, capture: chess.Move) -> str | None:
    """"the knight on c3 is pinned, so it can't take back", after `capture`, if that's the only reason nothing can."""
    after = b.copy(stack=False)
    after.push(capture)
    square, me = capture.to_square, after.turn
    if any(m.to_square == square for m in after.legal_moves) or after.is_check():
        return None
    guards = [s for s in after.attackers(me, square) if after.piece_type_at(s) != chess.KING]
    if not guards or not all(after.is_pinned(me, s) and square not in after.pin(me, s) for s in guards):
        return None
    guard = guards[0]
    return f"the {PIECE_NAMES[after.piece_type_at(guard)]} on {chess.square_name(guard)} is pinned, so it can't take back"


def _costly(after: chess.Board, reply: Sequence[chess.Move], me: chess.Color) -> int | None:
    """Which move of `reply` takes the most valuable of `me`'s pieces that isn't simply traded: one that isn't taken
    back, or that was worth more than what took it, and that hasn't just taken as much itself."""
    b, found, most = after.copy(stack=False), None, 0
    before = after.copy()
    before.pop()
    just = PIECE_VALUES.get(before.piece_type_at(after.peek().to_square), 0) if before.is_capture(after.peek()) else 0
    last = after.peek().to_square
    for i, move in enumerate(reply):
        worth = PIECE_VALUES[b.piece_type_at(move.to_square)] if b.turn != me and b.is_capture(move) and \
            not b.is_en_passant(move) else 0
        taker = PIECE_VALUES.get(b.piece_type_at(move.from_square), 100)
        taking = PIECE_VALUES.get(b.piece_type_at(move.to_square), 0)
        traded = move.to_square == last and just >= worth
        b.push(move)
        just, last = taking, move.to_square
        back = i + 1 < len(reply) and reply[i + 1].to_square == move.to_square
        if worth > most and not traded and (not back or taker < worth):
            found, most = i, worth
    return found


def _loses(board: chess.Board, line: Sequence[chess.Move], settled: int) -> Point | None:
    """How the move that starts `line` loses material: the capture that costs it, and what the move has to do with
    it. `settled`: how many moves of the line it takes to lose it."""
    move, reply = line[0], tuple(line[1:])
    me, after = board.turn, _played(board, line[:1])
    label, answer = numbered_san(board, move), numbered_san(after, reply[0])
    i = _costly(after, reply[:settled - 1], me)
    if i is None:
        if reply[0].promotion:
            return Point(f"{label} lets {answer} make a new {PIECE_NAMES[reply[0].promotion]}.", "asked", 2)
        # Nothing to point at but what the trades add up to.
        text = f"After {label} the engine's line is {_moves(after, reply[:settled - 1])}."
        return Point(text, "asked", settled) if settled <= READ else None
    b = _played(after, reply[:i])
    capture = reply[i]
    square, where = capture.to_square, chess.square_name(capture.to_square)
    piece = PIECE_NAMES[b.piece_type_at(square)]
    takes, lead = numbered_san(b, capture), _moves(after, reply[:i])
    then = f"after {lead}, {takes}" if lead else takes
    # Whether the piece was there before the move, and hasn't moved since.
    stood = all(m.from_square != square and m.to_square != square for m in line[:i + 1])
    stays = all(square not in (m.from_square, m.to_square) for m in reply[:i])
    pinned = _pinned_guard(b, capture)
    lost = _traded(board, line[:settled], me)
    # A tactic explains more than the capture that ends it, unless the capture comes at once.
    if i > 0 and (proved := tactic_in(after, reply[:3])) is not None and proved.theme != "doubleCheck":
        text = f"{label} runs into {answer}, which {proved.text}."
        return Point(text, "asked", 2, _squares(text))
    if square == move.to_square and stays:
        if board.is_capture(move):
            text = f"{label} takes a {PIECE_NAMES[board.piece_type_at(square) or chess.PAWN]}, but {then} takes the {piece}."
        elif not lead and lost == (f"a {piece}", ""):
            text = f"{label} puts the {piece} where {takes} takes it for nothing."
        else:
            text = f"{label} puts the {piece} on {where}, and {then} takes it."
    elif stood and move.from_square in board.attackers(me, square) and square not in after.attacks(move.to_square):
        text = f"{label} takes the {PIECE_NAMES[board.piece_type_at(move.from_square)]} away from guarding the {piece} on {where}, and {then} takes it."
    elif stood and i == 0 and move.from_square in chess.SquareSet.between(capture.from_square, square):
        taker = f"{PIECE_NAMES[after.piece_type_at(capture.from_square)]} on {chess.square_name(capture.from_square)}"
        text = f"{label} opens the line from the {taker} to the {piece} on {where}, and {takes} takes it."
    elif stood and _was_threatened(board, square):
        text = f"The {piece} on {where} was already under attack, and {label} leaves it there: {then} takes it."
    elif i == 0:
        text = f"{label} lets {takes} take the {piece} on {where}."
    elif i + 1 > READ:
        return None  # further on than anyone would follow
    else:
        text = f"After {label} the engine's line is {_moves(after, reply[:i + 1])}, and that takes the {piece} on {where}."
    if pinned:
        text = f"{text} T{pinned[1:]}." if ":" in text else f"{text[:-1]}: {pinned}."
    return Point(text, "asked", i + 2, _squares(text) or (where,))


async def _answered(board: chess.Board, line: Sequence[chess.Move], engine: Engine) -> Point:
    """What the engine's reply does, when no material goes: what it attacks, threatens or takes."""
    after, then = _played(board, line[:1]), _played(board, line[:2])
    label, answer = numbered_san(board, line[0]), numbered_san(after, line[1])
    before, coming = await engine.threat(after), await engine.threat(then)
    text, arrows = _does(after, line[1:], before, coming)
    text = f"The engine answers {label} with {answer}.{' ' if text else ''}{text}"
    return Point(text, "asked", 2, _squares(text), arrows)


async def _against(board: chess.Board, mine: Line, side: str, engine: Engine) -> list[Point]:
    """What's wrong with a move: the reply, and what it wins."""
    line, label = mine.pv, numbered_san(board, mine.move)
    after = _played(board, line[:1])
    them = _side(not board.turn)
    if drawn := _drawn(after):
        return [Point(drawn, "asked", 1)]
    if len(line) < 2:
        return []  # the engine has nothing to show for it
    answer, mate = numbered_san(after, line[1]), mine.score.mate()
    if mate is not None and mate < 0:
        end = _played(board, line)
        if mate == -1:
            why = f" {mate_reason(end)}" if end.is_checkmate() else ""
            return [Point(f"{label} runs into {answer}, and that's checkmate.{why}", "asked", 2, _squares(why))]
        if -mate <= LONG_MATE:
            return [Point(f"{label} runs into {answer}, and it's checkmate in {-mate}.", "asked", 2)]
        return [Point(f"After {label} {them} can force checkmate, though it takes {-mate} moves. It starts with {answer}.", "asked", 2)]
    if draw := _ends_in_a_draw(board, mine):
        return [Point(f"The engine answers {label} with {answer}. {draw}", "asked", min(len(line), SHOWN))]
    change, settled = _lasting(board, line, board.turn)
    if change <= -1 and (loses := _loses(board, line, settled)):
        points = [loses]
        cost = _cost(board, line[:settled], side, loses.at)
        if cost:
            points.append(Point(cost, "asked", settled))
        return points
    return [await _answered(board, line, engine)]


async def _instead(
    board: chess.Board, best: Line, side: str, engine: Engine, asked: bool = False, missed: bool = False
) -> Point:
    """The engine's own move, and what it does. `asked`: it's the move the question was about. `missed`: what's wrong
    with that one is only that it isn't this."""
    label, after = numbered_san(board, best.move), _played(board, best.pv[:1])
    where = "asked" if asked else "better"
    mate = best.score.mate()
    if after.is_checkmate():
        text = f"{label} is checkmate. {mate_reason(after)}"
        return Point(text, where, 1, _squares(text))
    text, arrows = _does(board, best.pv, await engine.threat(board), await engine.threat(after), positional=True)
    said = [text] if asked else [f"What it misses is {label}." if missed else f"The engine would play {label}.", text]
    if mate is not None and mate > 0:
        said.append(f"It's checkmate in {mate}.")
    else:
        change, settled = _lasting(board, best.pv, board.turn)
        found = _traded(board, best.pv[:settled], board.turn)
        # (Taking back only gets back what was lost the move before.)
        if change >= 1 and found and found[1] and "takes back" not in text:
            lost, won = found
            named = won.removeprefix("a ")
            if lost:
                said.append(f"When the trades are over, {side} has won {won} for {lost}.")
            elif won not in text and not any(f"{verb} the {named} on" in text for verb in ("takes", "wins")):
                said.append(f"The engine's line wins {won}.")
    text = " ".join(filter(None, said))
    return Point(text, where, 1, _squares(text), arrows)


# ------------------------------------------------------------------------------------------- the answer


def judge(best: Line, mine: Line) -> Verdict:
    """How `mine` compares with the engine's first choice, both weighed in the same search."""
    if mine.move == best.move:
        return "best"
    if mine.score >= best.score:
        return "equal"
    before, after = win_percent(best.score), win_percent(mine.score)
    loss, quickest, mate = before - after, best.score.mate(), mine.score.mate()
    mates = quickest is not None and quickest > 0  # there was a checkmate to give
    mated = mate is not None and mate < 0  # and here's one to be given
    if after >= WON and (mates or loss >= EVEN):
        return "still"
    if before <= LOST and (mated or loss >= EVEN):
        return "lost"
    if loss < EVEN and not mated:
        return "equal"
    return "little" if loss < LITTLE and not mated else "clear"


async def _weighed(board: chess.Board, move: chess.Move, engine: Engine) -> tuple[Line, Line]:
    """The engine's first choice, and `move`, scored by the same search."""
    look = await engine.analyse(board)
    best, mine = look.best, look.line_for(move)
    if best is None:
        raise RuntimeError(f"Engine returned no analysis for {board.fen()}")
    if mine is None:
        lines = await engine.weigh(board, [best.move, move], depth=DEPTH, time=TIME)
        found = {line.move: line for line in lines}
        if move not in found:
            raise RuntimeError(f"Engine returned nothing for {move.uci()} in {board.fen()}")
        best, mine = found.get(best.move, best), found[move]
    return await _whole(board, best, engine), await _whole(board, mine, engine)


async def _whole(board: chess.Board, line: Line, engine: Engine) -> Line:
    """`line` with an answer in it: a search can stop with only the move itself to show."""
    if len(line.pv) > 2:
        return line
    after = _played(board, line.pv[:1])
    if after.is_game_over() or _played(board, line.pv).is_checkmate():
        return line
    reply = (await engine.analyse(after)).best
    return Line(line.score, (line.move, *reply.pv)) if reply else line


async def why_not(board: chess.Board, move: chess.Move, engine: Engine) -> Answer:
    """What there is to say about `move`, which must be legal on `board`."""
    side, label = _side(board.turn), numbered_san(board, move)
    after = _played(board, [move])
    if after.is_checkmate():
        text = f"It ends the game. {mate_reason(after)}"
        return Answer("best", f"{label} is checkmate", (Point(text, "asked", 1, _squares(text)),), (Move(move.uci(), label),), ())
    best, mine = await _weighed(board, move, engine)
    win, had = win_percent(mine.score), win_percent(best.score)
    mate, quickest = mine.score.mate(), best.score.mate()
    better, line = numbered_san(board, best.move), _shown(board, mine)
    end = len(line)

    def answer(verdict: Verdict, title: str, *points: Point) -> Answer:
        said = tuple(p for p in points if p.text)
        return Answer(verdict, title, said, line, () if best.move == move else _shown(board, best))

    if board.legal_moves.count() == 1:
        stands = f"Even so, it's checkmate in {-mate}." if mate is not None and mate < 0 else \
            f"It leads to checkmate in {mate}." if mate is not None else f"After it, {_now(side, win)}."
        return answer("only", f"{label} is the only legal move", Point(
            f"There's nothing else {side} can play here. {_drawn(after) or stands}", "asked", 1))

    verdict = judge(best, mine)
    if verdict == "best":
        stands = f"Even so, it's checkmate in {-mate}: nothing holds out for longer." if mate is not None and mate < 0 else \
            "" if mate is not None else f"After it, {_now(side, win)}."
        return answer(
            verdict, f"{label} is the engine's choice", await _instead(board, mine, side, engine, asked=True),
            Point(_drawn(after) or stands, "asked", 1),
        )

    if verdict == "equal":
        stands = f"It's checkmate in {abs(mate)} either way." if mate is not None and mate == quickest else \
            f"{'Either way' if _stands(win) == _stands(had) else 'After it'}, {_now(side, win)}."
        if had - win < NOTHING:
            text = f"That's as good as anything: the engine's first choice is {better}, and there's nothing between them."
        else:
            text = f"The engine's first choice is {better}, but there's very little between them."
        return answer(verdict, f"{label} is {'fine' if win > 35 else 'as good as any'}", Point(text, "asked", 1), Point(_drawn(after) or "", "asked", 1), Point(stands, "asked", 1))

    loses_nothing = win > 44 and _lasting(board, mine.pv, board.turn)[0] >= 0
    wins = quickest is None and _lasting(board, best.pv, board.turn)[0] >= 1
    instead = await _instead(board, best, side, engine, missed=loses_nothing and wins)
    if verdict == "still":
        if mate is not None:
            points = [Point(f"It forces checkmate too, in {mate} moves, only more slowly.", "asked", end)]
        elif quickest is not None:
            points = [Point(f"{side} is still winning after it, but it lets a checkmate go.", "asked", 1)]
        else:
            against = await _against(board, mine, side, engine)
            points = [*against, Point(f"{side} is still winning after it, but by less.", "asked", end)]
        return answer(verdict, f"{label} still wins", *points, instead)

    against = await _against(board, mine, side, engine)
    if verdict == "lost":
        if quickest is not None and mate is not None:
            text = f"It's checkmate whatever {side} plays. {better} holds out longest, for {-quickest} moves."
        else:
            text = f"{side} was losing already, so it changes less than it looks."
        return answer(verdict, f"{label} makes a lost position worse", *against, Point(text, "asked", 1), instead)

    stands = Point("" if mate is not None else _change(side, had, win), "asked", end)
    worse = "a little worse" if verdict == "little" else "clearly worse"
    return answer(verdict, f"{label} is {worse}", *against, stands, instead)
