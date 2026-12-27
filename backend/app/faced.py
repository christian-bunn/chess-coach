"""A bot that opens as the student's own opponents do: in each position its reply is drawn from what the people they've
really played did there, as often as they did it. Someone who plays the Ponziani then practises against the answers
they meet. Where those games run out, the bot carries on with its own play (bots.py).

The positions come from the index the opening explorer uses (openings.OwnGames). Only games that were brought in count:
those played here were against the bots, whose own choices would come back round.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import chess

from .bots import BOTS, OPENINGS, _opening_moves
from .openings import OwnGames, name_of

if TYPE_CHECKING:
    from .background import GameLibrary

# One game says what one opponent did once. From two, it's something that comes up.
FEWEST_GAMES = 2

# Computers that can be the opponent in a game that was brought in: this app's bots, in a game copied out of here and
# pasted back, and Lichess's.
_BOT_NAMES = frozenset(bot.name for bot in BOTS)
_LICHESS_COMPUTER = re.compile(r"(lichess )?(ai|stockfish) level \d+", re.IGNORECASE)


@dataclass
class Faced:
    """Where a bot's move came from, in a game that follows the student's opponents."""

    games: int  # how many of their games had this move here; 0 when the games had run out and the move is the bot's own
    of: int  # how many of their games got to this position


def against_a_person(game: dict[str, Any]) -> bool:
    """Whether a game (as the library lists it) was brought in, and played against somebody."""
    opponent = game["opponent"] or ""
    if game["source"] == "app" or _LICHESS_COMPUTER.fullmatch(opponent):
        return False
    return not (game["source"] == "pgn" and opponent in _BOT_NAMES)


def games_to_follow(library: GameLibrary) -> dict[str, int]:
    """How many games there are to draw on, by the side the student had. Ones from a set position have no opening."""
    counts = {"white": 0, "black": 0}
    for game in library.list():
        if game["color"] in counts and not game["set_position"] and against_a_person(game):
            counts[game["color"]] += 1
    return counts


def reply(
    own: OwnGames, library: GameLibrary, board: chess.Board, rng: random.Random | None = None,
) -> tuple[chess.Move | None, Faced]:
    """The move for the side to move on `board`, as one of the student's opponents played it, or None when too few of
    the games got here (or all of them ended here)."""
    student = "black" if board.turn == chess.WHITE else "white"
    here = own.at(library, board, student, among=against_a_person)
    if here["games"] < FEWEST_GAMES or not here["moves"]:
        return None, Faced(0, here["games"])
    [move] = (rng or random.Random()).choices(here["moves"], weights=[m["games"] for m in here["moves"]])
    return chess.Move.from_uci(move["uci"]), Faced(move["games"], here["games"])


def on_the_way(board: chess.Board, practising: Sequence[str] | None) -> bool:
    """Whether the game is still on its way to the opening the student chose to practise (its line, in UCI). Until it's
    on the board the bot has to steer there; how to answer it is what the games are for."""
    if not practising or board.root().fen() != chess.STARTING_FEN:
        return False
    played = [move.uci() for move in board.move_stack]
    line = list(practising)[: _reached_after(tuple(practising))]
    return len(played) < len(line) and line[: len(played)] == played


def _reached_after(line: tuple[str, ...]) -> int:
    """How many moves of one of the bots' lines it takes to have the opening it's named after on the board, going by the
    family: the Queen's Gambit is there at 2. c4, though the line goes on to be declined. The whole line, if it isn't
    one of theirs."""
    names = {OPENINGS[key][0] for key in OPENINGS if _opening_moves(key) == line}
    board = chess.Board()
    for n, uci in enumerate(line, start=1):
        try:
            board.push_uci(uci)
        except ValueError:
            break
        if (here := name_of(board)) and any(name.startswith(here.name) for name in names):
            return n
    return len(line)
