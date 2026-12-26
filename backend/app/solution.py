"""Why a solution works, move by move: what each move does, why the opponent can't get out of it, what's wrong with
the move that looks more natural, and what it all comes to.

"The engine says it's best" isn't a reason. This says what the engine found, and nothing it didn't: a tactic is named
only if the line carries it out (tactics.tactic_in), a threat only if a search with the other side passing finds it
(EngineService.threat), and what happens after a different move only from the engine's own line for that move
(EngineService.weigh). What a move takes, attacks or pins is read off the board (explain.reasons).

A `Walk` is for a page that shows the solution a move at a time: every step has the squares it talks about, and an
`Aside` is a line that isn't the solution, to play out on the board.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import chess

from .coach import material_phrase
from .engine import Line
from .explain import POSITIONAL, reasons, takes_back
from .facts import PIECE_NAMES, real_threat
from .grading import MATERIAL_HORIZON, PIECE_VALUES, material_balance, material_change, numbered_san, win_percent
from .guide import is_passed
from .insights import exchange_gain
from .tactics import mate_reason, tactic_in

CLEAR = 10.0  # a move is clearly worse than another when it gives away this much of the winning chances
SACRIFICE = 2  # a move offers something when the opponent can take this much more than it took
MOST = 3  # sentences about one move
LONG_MATE = 3  # a longer checkmate than this isn't what anyone would see coming
SIDE_EFFECTS = ("Challenges the", "Still faces the", "Goes after the")
ZUGZWANG = 20.0  # having to move costs the opponent this much of their chances
THREAT = re.compile(r"Threatens [^.]*\.")
SQUARE = re.compile(r"\bon ([a-h][1-8])\b")  # "the knight on e5", "takes back on d5": never a move like "f4"
STEPS = {1: "one step", 2: "two steps", 3: "three steps", 4: "four steps", 5: "five steps"}

# What a tactic that has been proved makes it pointless to say again.
SAID_BY = {
    "fork": {"check", "fork", "attack"},
    "skewer": {"check", "attack"},
    "pin": {"pin", "attack"},
    "discoveredAttack": {"discover"},
    "discoveredCheck": {"check", "discover"},
    "doubleCheck": {"check", "discover"},
    "trappedPiece": {"attack"},
}
# What a defence is for.
DEFENDS = ("capture", "answer", "escape", "meet", "unpin", "check")


class Engine(Protocol):
    """What this needs of EngineService."""

    async def threat(self, board: chess.Board) -> Line | None: ...

    async def weigh(self, board: chess.Board, moves: Sequence[chess.Move] | None = None) -> tuple[Line, ...]: ...


@dataclass(frozen=True)
class Aside:
    """What happens after a move that isn't the solution's."""

    text: str
    at: int  # how many of the line's moves are played before it
    moves: tuple[str, ...]  # UCI: the other move, and the engine's answer to it


@dataclass(frozen=True)
class Step:
    ply: int  # which move of the line, from 0
    uci: str
    san: str  # "12.Nf7+"
    mine: bool  # whether it's the student's
    text: str
    squares: tuple[str, ...]  # the ones the text talks about
    arrows: tuple[tuple[str, str], ...]  # what's threatened, as moves to draw
    aside: Aside | None


@dataclass(frozen=True)
class Walk:
    steps: tuple[Step, ...]
    result: str | None  # how things stand at the end


def _side(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _name(board: chess.Board, square: chess.Square) -> str:
    return PIECE_NAMES[board.piece_type_at(square)]


def _taken(board: chess.Board, move: chess.Move) -> int:
    """What `move` takes, in pawns."""
    if board.is_en_passant(move):
        return 1
    return PIECE_VALUES.get(board.piece_type_at(move.to_square), 0)


def _offers(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """The piece `move` leaves to be taken, if taking it wins more than the move took: a sacrifice, or a blunder."""
    if board.piece_type_at(move.from_square) == chess.KING or after.is_game_over():
        return None
    if exchange_gain(after, move.to_square) - _taken(board, move) < SACRIFICE:
        return None
    return _name(after, move.to_square)


def _threat(after: chess.Board, threat: Line | None) -> str | None:
    """What the side that has just moved on `after` threatens, said plainly, when it's real but explain.reasons has
    left it out as not being a capture or a check."""
    if threat is None or not real_threat(after, threat):
        return None
    passed = after.copy(stack=False)
    passed.push(chess.Move.null())
    san = passed.san(threat.move)
    mate = threat.score.mate()
    if san.endswith("#") or mate == 1:
        return f"Threatens checkmate with {san}."
    if mate is not None and mate > 0:
        return f"Threatens {san}, which leads to checkmate."
    gain = material_change(passed, threat.pv, passed.turn)
    return f"Threatens {san}, which wins {material_phrase(gain)}." if gain >= 1 else None


def _moves(board: chess.Board, line: Sequence[chess.Move]) -> str:
    """`line`, played from `board`, as it's written: "17...Bb4+ 18.Ke2 Qc2+ 19.Kf3"."""
    probe, sans = board.copy(stack=False), []
    for move in line:
        sans.append(numbered_san(probe, move) if probe.turn == chess.WHITE or not sans else probe.san(move))
        probe.push(move)
    return " ".join(sans)


def _arrow(move: chess.Move) -> tuple[str, str]:
    return chess.square_name(move.from_square), chess.square_name(move.to_square)


def _defender_gone(board: chess.Board, move: chess.Move) -> str | None:
    """Why the piece `move` takes can be taken now: what guarded it two moves ago has been taken, or has left. The
    last two moves on `board` are the student's and the opponent's reply."""
    if len(board.move_stack) < 2 or not board.is_capture(move) or board.is_en_passant(move):
        return None
    target, them = move.to_square, not board.turn
    earlier = board.copy()
    reply, mine = earlier.pop(), earlier.pop()
    if earlier.piece_at(target) != board.piece_at(target) or board.attackers(them, target):
        return None  # it wasn't standing there, or it's still guarded
    guards = earlier.attackers(them, target)
    if mine.to_square in guards:
        return f"Nothing guards it now: you took the {_name(earlier, mine.to_square)} that did."
    if reply.from_square in guards:
        name, where = _name(earlier, reply.from_square), chess.square_name(reply.to_square)
        return f"Nothing guards it now: the {name} that did has gone to {where}."
    return None


def _passed_pawn(move: chess.Move, after: chess.Board) -> str | None:
    """"Pushes the passed pawn, two steps from queening": once it's past the middle of the board, or from anywhere
    when there are only kings and pawns left, and it's a race."""
    if after.piece_type_at(move.to_square) != chess.PAWN or not is_passed(after, move.to_square):
        return None
    rank = chess.square_rank(move.to_square)
    left = 7 - rank if after.color_at(move.to_square) == chess.WHITE else rank
    race = not (after.occupied & ~(after.kings | after.pawns))
    return f"Pushes the passed pawn, {STEPS[left]} from queening." if left in STEPS and (left <= 3 or race) else None


def _makes_way(board: chess.Board, rest: tuple[chess.Move, ...]) -> str | None:
    """"Clears the way for 27.Qh7#": the student's next move in the solution couldn't be played before this one,
    because the piece that moves now was standing in its way, or on the square it goes to."""
    if len(rest) < 3:
        return None
    move, coming = rest[0], rest[2]
    if coming in board.legal_moves or coming.from_square == move.to_square:
        return None
    later = board.copy(stack=False)
    for played in rest[:2]:
        later.push(played)
    san = numbered_san(later, coming)
    if move.from_square in chess.SquareSet.between(coming.from_square, coming.to_square):
        return f"Clears the way for {san}."
    if move.from_square == coming.to_square:
        return f"Makes room for {san}."
    return None


def _pressure(board: chess.Board, move: chess.Move, after: chess.Board) -> str | None:
    """"Puts pressure on the pawn on d6": the piece that moved attacks something it didn't before, guarded or not."""
    them, before = not board.turn, board.attacks(move.from_square)
    new = [
        square for square in after.attacks(move.to_square)
        if after.color_at(square) == them and after.piece_type_at(square) != chess.KING and square not in before
    ]
    if not new or after.piece_type_at(move.to_square) == chess.KING:
        return None
    target = max(new, key=lambda square: PIECE_VALUES[after.piece_type_at(square)])
    return f"Puts pressure on the {_name(after, target)} on {chess.square_name(target)}."


def _mine(
    board: chess.Board, rest: tuple[chess.Move, ...], threat_before: Line | None, threat_after: Line | None,
    positional: bool = False,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """What the student's move does, and the move it threatens, if it says so. Nothing at all for a move with nothing
    to point at. `positional`: what an opening move is for (development, the centre) is worth saying too, and not
    only when there's nothing else."""
    move = rest[0]
    after = board.copy()
    after.push(move)
    if after.is_checkmate():
        return f"Checkmate. {mate_reason(after)}", ()
    everything = reasons(board, move, threat_before, threat_after)
    found = [(kind, text) for kind, text in everything if kind not in POSITIONAL]
    # Facing a piece of the same kind is seldom what a move in a puzzle is for.
    found = [(kind, text) for kind, text in found if not text.startswith(SIDE_EFFECTS)]
    pushed = None if board.is_capture(move) or move.promotion else _passed_pawn(move, after)
    if pushed and threat_after is not None and threat_after.move.from_square == move.to_square:
        # Every push of a passed pawn threatens the next one, and that's all there is to say.
        found = [(kind, text) for kind, text in found if kind != "threat"]
        threat_after = None
    said = [text for kind, text in found if kind == "capture"]
    if said and (gone := _defender_gone(board, move)):
        said = [said[0].replace(", which isn't defended.", "."), gone]
    if move.promotion:
        said.append(f"Makes a new {PIECE_NAMES[move.promotion]}.")
    proved = tactic_in(board, rest)
    if proved is not None:
        said.append(_sentence(proved.text))
        found = [(kind, text) for kind, text in found if kind not in SAID_BY.get(proved.theme, ())]
    said += [text for kind, text in found if kind != "capture"]
    threat = None if any(kind == "threat" for kind, _ in found) else _threat(after, threat_after)
    # Not if it only takes something that's already been pointed at.
    if threat and f"on {chess.square_name(threat_after.move.to_square)}" not in " ".join(said):
        said.append(threat)
    if (offered := _offers(board, move, after)) and len(said) < MOST:
        said.append(f"It leaves the {offered} to be taken.")
    # Uncovering an attack already says a line was opened.
    if not any(text.startswith("Uncovers") for text in said) and (way := _makes_way(board, rest)):
        said.insert(min(len(said), MOST - 1), way)
    if pushed:
        said.append(pushed)
    if not said or (positional and len(said) < 2):
        said += [text for kind, text in everything if kind in POSITIONAL and kind != "quiet"][: 2 - len(said)]
    if not said and (pressure := _pressure(board, move, after)):
        said.append(pressure)
    said = said[:MOST]
    threatens = any(text.startswith("Threatens") for text in said) and threat_after is not None
    return " ".join(said), ((_arrow(threat_after.move),) if threatens else ())


async def _quiet(after: chess.Board, move: chess.Move, threat_after: Line | None, engine: Engine) -> str:
    """A move with nothing to point at: where it goes, and whether it's the opponent having to move that hurts them
    (they'd be fine if they could pass, and aren't when they can't)."""
    went = f"The {_name(after, move.to_square)} goes to {chess.square_name(move.to_square)}."
    if threat_after is None or after.is_game_over():
        return went
    replies = await engine.weigh(after)
    if not replies:
        return went
    if (100 - win_percent(replies[0].score)) - win_percent(threat_after.score) < ZUGZWANG:
        return went
    return f"{went} Now {_side(after.turn)} has to move, and every move there is makes things worse."


def _setting(board: chess.Board, move: chess.Move, threat_after: Line | None) -> tuple[str, tuple[tuple[str, str], ...]]:
    """What the opponent's move before the puzzle does: what the student is up against."""
    found = [text for kind, text in reasons(board, move, None, threat_after) if kind not in POSITIONAL][:2]
    threatens = any(text.startswith("Threatens") for text in found) and threat_after is not None
    return " ".join(found) or "The move just played.", ((_arrow(threat_after.move),) if threatens else ())


def _theirs(board: chess.Board, move: chess.Move, last: chess.Move, threat: Line | None) -> str:
    """What the opponent's reply does about the student's move `last`. `threat`: what the student was threatening."""
    legal = list(board.legal_moves)
    if len(legal) == 1:
        return "The only legal move."
    piece = board.piece_type_at(move.from_square)
    if board.is_check():
        checkers = board.checkers()
        if board.is_capture(move) and move.to_square in checkers:
            return f"Takes the {_name(board, move.to_square)} that gives check."
        if piece != chess.KING:
            return "Blocks the check."
        forced = all(board.piece_type_at(m.from_square) == chess.KING and m.to_square not in checkers for m in legal)
        return ("The king has to move: the check can't be blocked, and the piece giving it can't be taken."
                if forced else "The king steps out of check.")
    if board.is_capture(move) and move.to_square == last.to_square:
        return f"Takes the {_name(board, move.to_square)}."
    found = [(kind, text) for kind, text in reasons(board, move, threat, None) if kind not in POSITIONAL]
    for wanted in (DEFENDS, [kind for kind, _ in found]):
        if said := next((text for kind, text in found if kind in wanted), None):
            return said
    after = board.copy(stack=False)
    after.push(move)
    return _passed_pawn(move, after) or f"The {PIECE_NAMES[piece]} goes to {chess.square_name(move.to_square)}."


def _follow_up(board: chess.Board, line: Line, student: chess.Color) -> str | None:
    """What the student does after the opponent's `line`, if it's something to point at: "14.Rh3# is checkmate"."""
    if len(line.pv) < 2:
        return None
    after = board.copy()
    after.push(line.move)
    answer = line.pv[1]
    san = numbered_san(after, answer)
    mate = line.score.mate()  # for the opponent, who is to move on `board`
    mated = mate is not None and mate < 0
    if mated and -mate <= LONG_MATE:
        return f"{san} is checkmate" if mate == -1 else f"{san} forces checkmate in {-mate}"
    gain = material_change(board, line.pv, student)
    if after.is_capture(answer) and not after.is_en_passant(answer) and _taken(after, answer) >= 3 and (mated or gain >= 1):
        return f"{san} takes the {_name(after, answer.to_square)}"
    if mated:
        return f"{san} forces checkmate in {-mate}"
    return f"{san} wins {material_phrase(gain)}" if gain >= 1 else None


async def _if_instead(
    board: chess.Board, ply: int, played: chess.Move, last: chess.Move, coming: chess.Move | None,
    student: chess.Color, engine: Engine,
) -> Aside | None:
    """The reply most people would expect in place of `played`, and what happens then: taking the piece that has just
    moved, or the other way out of a check. `coming` is the student's next move in the solution: another reply that's
    answered the same way isn't worth showing."""
    legal = list(board.legal_moves)
    takes = [m for m in legal if m.to_square == last.to_square and board.is_capture(m) and m != played]
    if takes and played.to_square != last.to_square:
        others, taking = takes, True
    elif board.is_check() and 2 <= len(legal) <= 4:
        others, taking = [m for m in legal if m != played], False
    else:
        return None
    weighed = await engine.weigh(board, others)
    if not weighed:
        return None
    line = weighed[0]  # the best of them, for the opponent
    then = _follow_up(board, line, student)
    if then is None:
        return None
    if not taking and (line.pv[1] == coming or " wins a pawn" in then or " wins two pawns" in then):
        return None  # the same answer as in the solution, or not much of one
    them, san = _side(board.turn), numbered_san(board, line.move)
    if taking:
        text = f"If {them} takes the {_name(board, last.to_square)} with {san}, {then}."
    else:
        text = f"If {them} plays {san} instead, {then}."
    return Aside(text, ply, tuple(m.uci() for m in line.pv[:2]))


def _well(win: float) -> str | None:
    """How well the student stands with these winning chances, after "you're", if it's well enough to say."""
    return "winning" if win >= 85 else "clearly better" if win >= 65 else "no worse" if win >= 45 else None


async def _as_in_the_game(
    board: chess.Board, ply: int, punished: chess.Move, student: chess.Color, engine: Engine
) -> Aside | None:
    """What happens now if the opponent plays `punished`, the reply that punished the student's move in the game."""
    weighed = await engine.weigh(board, [punished])
    if not weighed:
        return None
    line, san = weighed[0], numbered_san(board, punished)
    then = _follow_up(board, line, student)
    if then is not None:
        text = f"{san}, which punished your move in the game, doesn't work now: {then}."
    elif (well := _well(100 - win_percent(line.score))) is not None:
        text = f"{san}, which punished your move in the game, doesn't hurt now: the engine still has you {well}."
    else:
        return None
    return Aside(text, ply, tuple(m.uci() for m in line.pv[:2]))


def _tempting(board: chess.Board, wanted: chess.Move) -> chess.Move | None:
    """The move most people would look at first, if it isn't the answer: taking back, or the biggest thing there is
    to take."""
    captures = [m for m in board.legal_moves if board.is_capture(m) and m != wanted]
    if not captures:
        return None

    def cost(move: chess.Move) -> int:
        return PIECE_VALUES.get(board.piece_type_at(move.from_square), 100)

    back = [m for m in captures if takes_back(board, m)]
    if back:
        return min(back, key=cost)
    best = max(captures, key=lambda m: (_taken(board, m), -cost(m)))
    return best if _taken(board, best) >= 3 else None  # a pawn isn't what anyone's eye goes to first


def _standing(win: float) -> str:
    """How the student stands with these winning chances, after "leaves"."""
    if win >= 85:
        return "you winning, but much less clearly"
    if win >= 65:
        return "you only a little better"
    if win >= 35:
        return "the game level"
    return "you worse"


def _against(board: chess.Board, other: Line, best: Line, natural: bool) -> str | None:
    """What's wrong with `other`, compared with the solution's move `best`."""
    move, me = other.move, board.turn
    san = numbered_san(board, move)
    after = board.copy()
    after.push(move)
    reply = other.pv[1] if len(other.pv) > 1 else None
    if reply is None:
        return None
    answer = numbered_san(after, reply)
    mate, quickest = other.score.mate(), best.score.mate()
    win = win_percent(other.score)
    # What the reply wins by taking, over and above what the move itself took.
    lost = exchange_gain(after, reply.to_square) - _taken(board, move) \
        if after.is_capture(reply) and not after.is_en_passant(reply) else 0
    if mate is not None and mate < 0:
        what = f"{answer} is checkmate" if mate == -1 else f"{answer} leads to checkmate"
    elif lost >= 2 and material_change(board, other.pv, me) <= -1:
        what = f"{answer} takes your {_name(after, reply.to_square)}"
    elif quickest is not None and quickest > 0 and win >= 85:
        if not natural:
            return None
        return f"{san} wins too, but more slowly: there's a checkmate in {quickest}." if quickest > 1 else \
            f"{san} wins too, but there's a checkmate at once."
    else:
        what = f"{answer} leaves {_standing(win)}"
    if not natural:
        return f"Nothing else does as well. After the next best move, {san}, {what}."
    how = "Taking back with" if takes_back(board, move) else f"Taking the {_name(board, move.to_square)} with" \
        if board.piece_type_at(move.to_square) else "Taking with"
    return f"{how} {san} looks natural, but {what}."


async def _why_not(board: chess.Board, ply: int, wanted: chess.Move, first: bool, engine: Engine) -> Aside | None:
    """The move the student might have played in place of `wanted`, and what's wrong with it. For their first move,
    if nothing looks natural, the next best move there is: how far behind it is says why the answer is the answer."""
    after = board.copy()
    after.push(wanted)
    tempting = _tempting(board, wanted)
    if after.is_checkmate() or (tempting is None and not first):
        return None  # nobody needs telling why not something else when the answer is checkmate
    weighed = await engine.weigh(board, None if tempting is None else [wanted, tempting])
    best = next((line for line in weighed if line.move == wanted), None)
    other = next((line for line in weighed if line.move != wanted), None)
    if best is None or other is None:
        return None
    mate, slower = best.score.mate(), other.score.mate()
    quicker = mate is not None and mate > 0 and not (slower is not None and 0 < slower <= mate)
    if win_percent(best.score) - win_percent(other.score) < CLEAR and not quicker:
        return None  # it's about as good, so there's nothing true to say against it
    text = _against(board, other, best, natural=tempting is not None)
    return Aside(text, ply, tuple(m.uci() for m in other.pv[:2])) if text else None


async def _result(board: chess.Board, student: chess.Color, engine: Engine) -> str | None:
    """How things stand at the end of a line that stops before anything is settled: what the engine sees coming."""
    if board.is_game_over() or board.turn == student:
        return None
    weighed = await engine.weigh(board)
    if not weighed:
        return None
    best, them = weighed[0], _side(board.turn)
    mate = best.score.mate()
    if mate is not None and -LONG_MATE <= mate < 0:
        return f"Whatever {them} plays, it's checkmate next move." if mate == -1 else \
            f"Whatever {them} plays, it's checkmate in {-mate}."
    gain = material_change(board, best.pv, student)
    if gain >= 1 and len(best.pv) > 1:
        # The engine's line as far as the move of the student's that wins it.
        probe, shown, start = board.copy(stack=False), [], material_balance(board, student)
        for move in best.pv[:MATERIAL_HORIZON]:
            shown.append(move)
            probe.push(move)
            if probe.turn != student and material_balance(probe, student) - start >= gain:
                break
        start = f"{them} can't hold everything together. The engine's line is" if gain >= 2 else "The engine's line is"
        return f"{start} {_moves(board, shown)}, and you win {material_phrase(gain)}."
    win = 100 - win_percent(best.score)
    if win >= 85:
        return "The engine has you winning from here."
    if win >= 65:
        return "You come out of it clearly better."
    if win >= 35:
        return "That holds the balance."
    return "You're still worse, but this is the move that gives you the best chances."


def _squares(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(SQUARE.findall(text)))


async def walk(
    start: chess.Board,
    line: Sequence[chess.Move],
    student: chess.Color,
    engine: Engine,
    *,
    alternatives: bool = True,
    positional: bool = False,
    punished: chess.Move | None = None,
    result: bool = True,
) -> Walk:
    """`line`, played from `start`, explained a move at a time. `student` is the side whose moves are the answers; a
    line that starts with the other side's move starts with the move that sets the puzzle.

    `alternatives`: whether to say what's wrong with other moves of the student's. `positional`: whether what an
    opening move is for is worth saying. `punished`: the reply that punished the move the student played here in a
    game, to show that it doesn't work against this one. `result`: whether to say how things stand at the end."""
    board = start.copy()
    line = tuple(line)
    steps: list[Step] = []
    last: chess.Move | None = None
    answers, replies = 0, 0
    threats: set[str] = set()
    for ply, move in enumerate(line):
        mine = board.turn == student
        after = board.copy()
        after.push(move)
        before, coming = await engine.threat(board), await engine.threat(after)
        aside: Aside | None = None
        arrows: tuple[tuple[str, str], ...] = ()
        if mine:
            text, arrows = _mine(board, line[ply:], before, coming, positional)
            text = text or await _quiet(after, move, coming, engine)
            # A threat that was there after the last move too is still there, not new.
            for threat in THREAT.findall(text):
                if threat in threats:
                    text = text.replace(threat, "Still t" + threat[1:])
                threats.add(threat)
            if alternatives:
                aside = await _why_not(board, ply, move, answers == 0, engine)
            answers += 1
        elif last is None:
            text, arrows = _setting(board, move, coming)
        else:
            text = _theirs(board, move, last, before)
            following = line[ply + 1] if ply + 1 < len(line) else None
            aside = await _if_instead(board, ply, move, last, following, student, engine)
            if aside is None and replies == 0 and punished is not None and punished != move and punished in board.legal_moves:
                aside = await _as_in_the_game(board, ply, punished, student, engine)
            replies += 1
        steps.append(Step(ply, move.uci(), numbered_san(board, move), mine, text, _squares(text), arrows, aside))
        board.push(move)
        last = move
    return Walk(tuple(steps), await _result(board, student, engine) if result else None)
