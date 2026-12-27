"""The opponents, how they choose their moves, and the student's playing rating against them.

A weakened Stockfish plays like a strong engine that throws a piece away now and then, which teaches the wrong
lessons. These bots go wrong the way people do. For each move a bot:

1. takes in the board at a glance, and only considers the few moves that catch its eye (choose_move);
2. gets the truth about those from the engine;
3. misses some of it. Every way a move can go wrong or right (it leaves a piece where it can be taken, it walks
   into a fork, it wins a queen) has a difficulty, and the higher the bot's skill, the more likely it sees it. A
   problem it misses leaves the move looking as good as it did at a glance (_judge);
4. plays the move that looks best to it, bent by its style and its taste for natural moves.

So the errors come from missed tactics, there are more of them in sharp positions, and there are fewer the
stronger the bot. How strong each bot really is comes from tools/calibrate_bots.py, which plays them against
each other and against Stockfish's own rated settings. The two strongest are plain Stockfish.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import chess
import chess.engine

from .engine import EngineService, Line
from .grading import PIECE_VALUES, material_balance, material_change
from .levels import LEVELS_BY_ID
from .storage import fill, iso, opened, write_json

# ---------------------------------------------------------------------------------------- styles


@dataclass(frozen=True)
class Style:
    """What a bot likes. The first group is in pawns, added to how good a move looks (less so for strong bots)."""

    id: str
    name: str
    checks: float = 0.0  # giving check
    attack: float = 0.0  # moving towards the enemy king, or attacking something
    grab: float = 0.0  # taking anything that's free or looks it
    trade: float = 0.0  # even swaps
    pawns: float = 0.0  # pushing pawns
    queen: float = 0.0  # bringing the queen out early
    gamble: float = 0.0  # how much of a pawn it will give up without minding
    # Points of skill added to noticing its own chances, and the danger to itself.
    chances: int = 0
    danger: int = 0


STYLES = {
    style.id: style
    for style in (
        Style("explorer", "Explorer", pawns=0.35, grab=0.2, checks=0.2),
        Style("grabber", "Grabber", grab=0.6, danger=-60, chances=40),
        Style("attacker", "Attacker", checks=0.45, attack=0.4, queen=0.6, trade=-0.25, chances=120, danger=-120),
        Style("hunter", "Hunter", checks=0.2, attack=0.2, chances=150, danger=-50),
        Style("classical", "Classical"),
        Style("trader", "Trader", trade=0.8, grab=0.1),
        Style("gambiteer", "Gambiteer", attack=0.35, checks=0.2, trade=-0.2, gamble=0.7, chances=100, danger=-100),
        Style("defender", "Defender", attack=-0.2, checks=-0.1, pawns=-0.1, trade=0.15, chances=-120, danger=140),
        Style("allrounder", "All-rounder", attack=0.1),
        Style("squeezer", "Squeezer", trade=-0.2, pawns=0.15, danger=60, chances=-40),
        Style("engine", "Engine"),
    )
}

# -------------------------------------------------------------------------------------- openings

# The lines the bots know: the name as the opening list has it (data/openings), and the moves.
OPENINGS: dict[str, tuple[str, str]] = {
    # As White
    "italian": ("Italian Game", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3"),
    "italian-knights": ("Italian Game: Two Knights Defense", "e4 e5 Nf3 Nc6 Bc4 Nf6 d3"),
    "ruy-lopez": ("Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O"),
    "scotch": ("Scotch Game", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4"),
    "four-knights": ("Four Knights Game", "e4 e5 Nf3 Nc6 Nc3 Nf6"),
    "ponziani": ("Ponziani Opening", "e4 e5 Nf3 Nc6 c3 Nf6 d4"),
    "vienna": ("Vienna Game", "e4 e5 Nc3 Nf6 Bc4"),
    "vienna-gambit": ("Vienna Game", "e4 e5 Nc3 Nf6 f4"),
    "queen-raid": ("King's Pawn Game: Wayward Queen Attack", "e4 e5 Qh5 Nc6 Bc4"),
    "bishops": ("Bishop's Opening", "e4 e5 Bc4 Nf6 d3"),
    "kings-gambit": ("King's Gambit", "e4 e5 f4 exf4 Nf3"),
    "danish": ("Danish Gambit", "e4 e5 d4 exd4 c3 dxc3 Bc4"),
    "open-sicilian": ("Sicilian Defense", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3"),
    "smith-morra": ("Sicilian Defense: Smith-Morra Gambit", "e4 c5 d4 cxd4 c3 dxc3 Nxc3"),
    "french-advance": ("French Defense: Advance Variation", "e4 e6 d4 d5 e5"),
    "french-exchange": ("French Defense: Exchange Variation", "e4 e6 d4 d5 exd5 exd5"),
    "french-main": ("French Defense", "e4 e6 d4 d5 Nc3 Nf6"),
    "caro-exchange": ("Caro-Kann Defense: Exchange Variation", "e4 c6 d4 d5 exd5 cxd5 Bd3"),
    "caro-advance": ("Caro-Kann Defense: Advance Variation", "e4 c6 d4 d5 e5 Bf5"),
    "london": ("Queen's Pawn Game", "d4 d5 Bf4 Nf6 e3 e6 Nf3"),
    "london-knight": ("Indian Defense", "d4 Nf6 Bf4 e6 e3"),
    "queens-gambit": ("Queen's Gambit Declined", "d4 d5 c4 e6 Nc3 Nf6"),
    "queens-gambit-slav": ("Slav Defense", "d4 d5 c4 c6 Nf3 Nf6"),
    "queens-gambit-taken": ("Queen's Gambit Accepted", "d4 d5 c4 dxc4 e3"),
    "queens-pawn": ("Queen's Pawn Game", "d4 d5 e3"),
    "english": ("English Opening", "c4 e5 Nc3 Nf6"),
    # As Black
    "e5-italian": ("Italian Game: Giuoco Piano", "e4 e5 Nf3 Nc6 Bc4 Bc5"),
    "e5-two-knights": ("Italian Game: Two Knights Defense", "e4 e5 Nf3 Nc6 Bc4 Nf6"),
    "e5-lopez": ("Ruy Lopez: Morphy Defense", "e4 e5 Nf3 Nc6 Bb5 a6"),
    "e5-scotch": ("Scotch Game", "e4 e5 Nf3 Nc6 d4 exd4"),
    "e5-ponziani-knight": ("Ponziani Opening", "e4 e5 Nf3 Nc6 c3 Nf6 d4 Nxe4 d5 Ne7"),
    "e5-ponziani-pawn": ("Ponziani Opening", "e4 e5 Nf3 Nc6 c3 d5 Qa4"),
    "e5-ponziani-bishop": ("Ponziani Opening", "e4 e5 Nf3 Nc6 c3 Bc5"),
    "e5-philidor": ("Philidor Defense", "e4 e5 Nf3 d6"),
    "e5-petrov": ("Petrov's Defense", "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4"),
    "e5-elephant": ("Elephant Gambit", "e4 e5 Nf3 d5"),
    "french": ("French Defense", "e4 e6 d4 d5"),
    "caro-kann": ("Caro-Kann Defense", "e4 c6 d4 d5"),
    "scandinavian": ("Scandinavian Defense", "e4 d5 exd5 Qxd5 Nc3 Qa5"),
    "sicilian": ("Sicilian Defense", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6"),
    "d4-d5": ("Queen's Pawn Game", "d4 d5"),
    "d4-london": ("Queen's Pawn Game", "d4 d5 Bf4 Nf6 e3 e6"),
    "d4-declined": ("Queen's Gambit Declined", "d4 d5 c4 e6 Nc3 Nf6"),
    "d4-taken": ("Queen's Gambit Accepted", "d4 d5 c4 dxc4"),
    "d4-slav": ("Slav Defense", "d4 d5 c4 c6 Nf3 Nf6"),
    "d4-kings-indian": ("King's Indian Defense", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6"),
    "d4-nimzo": ("Nimzo-Indian Defense", "d4 Nf6 c4 e6 Nc3 Bb4"),
    "d4-budapest": ("Indian Defense: Budapest Gambit", "d4 Nf6 c4 e5"),
    "d4-englund": ("Englund Gambit", "d4 e5"),
}

# 1...e5 and 2...Nc6, with a sensible answer to whatever White tries third.
OPEN_GAME = ("e5-italian", "e5-two-knights", "e5-lopez", "e5-scotch",
             "e5-ponziani-knight", "e5-ponziani-pawn", "e5-ponziani-bishop")


@cache
def _opening_moves(key: str) -> tuple[str, ...]:
    """The moves of one of OPENINGS, in UCI."""
    board = chess.Board()
    return tuple(board.push_san(san).uci() for san in OPENINGS[key][1].split())


# ------------------------------------------------------------------------------------------ bots


@dataclass(frozen=True)
class Bot:
    id: str
    name: str
    about: str  # its personality, in one line
    rating: int  # what the student sees; approximate
    skill: int  # how much it notices; set by calibration so that it plays at about `rating`
    style: Style
    tip: str  # how to beat it, in one line
    greeting: str
    on_win: str  # what it says when it wins, loses and draws
    on_loss: str
    on_draw: str
    colour: str  # the avatar: a colour and a simple shape
    shape: Literal["circle", "square", "triangle", "diamond", "hexagon", "star", "drop", "shield"]
    white: tuple[str, ...] = ()  # the openings it picks from (keys of OPENINGS); listed twice, played twice as often
    black: tuple[str, ...] = ()
    level: str | None = None  # plays as this Stockfish level (levels.py) instead of like a person

    def card(self) -> dict[str, Any]:
        """What the student's screen needs to show it."""
        return {
            "id": self.id,
            "name": self.name,
            "about": self.about,
            "rating": self.rating,
            "style": self.style.name,
            "tip": self.tip,
            "greeting": self.greeting,
            "on_win": self.on_win,
            "on_loss": self.on_loss,
            "on_draw": self.on_draw,
            "avatar": {"colour": self.colour, "shape": self.shape},
        }


# The skills were set from about 3,700 games on 26 December 2026 (tools/calibrate_bots.py). In the last two rounds,
# 2,200 games with skills a little either side of these, every bot came out within about 130 points of the rating shown,
# in the right order, give or take 60 to 150 points. Seven of them (Pebble, Biscuit, Thistle, Wren, Cobbler, Bramble
# and Kestrel) had been set between measured neighbours, so on 27 December all eleven were measured at exactly these
# skills, 1,869 games in all, 144 to 433 each. What that found, with the rating shown first:
#   Pebble 400: 326 (give or take 124)   Biscuit 550: 560 (101)   Thistle 700: 619 (96)   Wren 850: 840 (88)
#   Cobbler 1000: 948 (84)   Ember 1150: 1166 (69)   Bramble 1300: 1283 (40)   Kestrel 1450: 1407 (34)
#   Marlow 1600: 1569 (48)   Sable 1800: 1827 (67)   Orrin 2000: 1991 (84)
# All in the right order, and none more than about 80 points from its rating, so the skills stay as they are. Below
# 1320 there's no fixed strength to measure against, so those rest on the bots' results against each other.
# Change a style or how moves are chosen, and they need doing again.
BOTS: tuple[Bot, ...] = (
    Bot("pebble", "Pebble", "Just learnt how the pieces move, and loves them all equally.", 400, -1160,
        STYLES["explorer"],
        "Look for free pieces on every move. There will be some.",
        "Hello! I know how the horsey one goes now.",
        "I won? I won! Can we do it again?",
        "Good game! I'm still not sure where my queen went.",
        "Nobody wins? That's quite nice, actually.",
        "#9ca3af", "circle",
        ("queens-pawn", "italian", "bishops", "four-knights"),
        ("e5-philidor", "e5-italian", "d4-d5")),
    Bot("biscuit", "Biscuit", "Sees something tasty and takes it. Asks questions later.", 550, -705,
        STYLES["grabber"],
        "Leave no crumbs: keep your pieces protected, and check what its greedy captures leave behind.",
        "Ooh, is that pawn anyone's?",
        "Delicious. Thank you for having me.",
        "I may have bitten off too much.",
        "We both cleaned our plates.",
        "#d97706", "circle",
        ("scotch", "italian", "vienna"),
        ("e5-scotch", "e5-italian", "scandinavian", "d4-taken")),
    Bot("thistle", "Thistle", "Checks first, thinks second. The queen comes out early.", 700, 90,
        STYLES["attacker"],
        "Stay calm, guard f7 (or f2), and gain time by attacking the queen as you bring your pieces out.",
        "Hope your king is comfortable. It won't be for long.",
        "Told you! Straight at the king.",
        "Fine. Next time I'll attack faster.",
        "I was one check away. Maybe two.",
        "#db2777", "triangle",
        ("queen-raid", "queen-raid", "bishops", "italian"),
        ("e5-italian", "e5-two-knights", "e5-ponziani-bishop", "d4-englund", "d4-d5")),
    Bot("wren", "Wren", "Plays the classic opening moves, politely and in order.", 850, 165,
        STYLES["classical"],
        "It develops well but misses simple tactics. Look for forks and pins once the pieces are out.",
        "Lovely day for a proper opening. Knights before bishops?",
        "Good, sensible moves do add up.",
        "Well played. I'll go back over that one.",
        "Evenly matched. Shall we go again?",
        "#0891b2", "drop",
        ("italian", "italian-knights", "four-knights", "scotch", "ponziani", "french-exchange", "caro-exchange"),
        (*OPEN_GAME, "d4-declined", "d4-london")),
    Bot("cobbler", "Cobbler", "Swaps everything off and gets to the endgame by teatime.", 1000, 470,
        STYLES["trader"],
        "Only swap when it helps you. Swaps are good when you're ahead, so win something first.",
        "Shall we clear some of this clutter?",
        "Simple does it.",
        "You kept the right pieces on. Nicely done.",
        "All tidied away. A draw, then.",
        "#78716c", "square",
        ("scotch", "four-knights", "queens-pawn", "french-exchange", "caro-exchange", "london"),
        ("e5-petrov", "e5-scotch", "e5-lopez", "e5-two-knights", "e5-ponziani-knight", "caro-kann", "d4-declined")),
    Bot("ember", "Ember", "Gives away pawns for a quick attack, and usually means to.", 1150, 1120,
        STYLES["gambiteer"],
        "Take the pawn if it's safe, then get your king castled. Its attack fades once you've developed.",
        "I've got a present for you. It's a pawn.",
        "Worth every pawn.",
        "The attack was beautiful, though. You saw that, didn't you?",
        "All that fire and we end up here.",
        "#ea580c", "drop",
        ("danish", "kings-gambit", "vienna-gambit", "smith-morra", "french-advance", "caro-advance"),
        ("e5-elephant", "e5-two-knights", "e5-scotch", "e5-ponziani-pawn", "d4-budapest", "d4-englund")),
    Bot("bramble", "Bramble", "Builds a hedge around the king and waits for you to run into it.", 1300, 1130,
        STYLES["defender"],
        "Don't rush. Improve your pieces first, then open a line where you have more of them than it does.",
        "Come in if you like. Mind the thorns.",
        "Patience. It works more often than you'd think.",
        "You found the gap. Well done.",
        "Nothing got in, nothing got out.",
        "#16a34a", "shield",
        ("london", "london-knight", "queens-pawn"),
        ("caro-kann", "french", "e5-philidor", "d4-slav", "d4-declined")),
    Bot("kestrel", "Kestrel", "Hovers, waits, then dives at the first loose piece.", 1450, 1535,
        STYLES["hunter"],
        "Before each move, check which of your pieces are undefended. That's what it's watching.",
        "I can see everything from up here.",
        "One loose piece is all it takes.",
        "You left me nothing to dive at.",
        "Circling again, then.",
        "#2563eb", "triangle",
        ("italian", "scotch", "vienna-gambit", "open-sicilian", "french-main", "caro-advance"),
        ("sicilian", "e5-two-knights", "e5-ponziani-knight", "e5-lopez", "d4-kings-indian")),
    Bot("marlow", "Marlow", "A bit of everything, done properly.", 1600, 1755,
        STYLES["allrounder"],
        "It won't fall for one-move threats. Make two threats at once, or win slowly with better pieces.",
        "Good to see you. Let's have a proper game.",
        "A good game. Have a look at where it turned.",
        "Very well played. You earned that.",
        "A fair result, I think.",
        "#7c3aed", "hexagon",
        ("italian", "ruy-lopez", "queens-gambit", "queens-gambit-slav", "open-sicilian", "french-main",
         "caro-advance", "english"),
        (*OPEN_GAME, "sicilian", "caro-kann", "d4-declined", "d4-nimzo")),
    Bot("sable", "Sable", "Takes a little space, then a little more, and never hurries.", 1800, 1860,
        STYLES["squeezer"],
        "Don't sit still. Push a pawn to break up its centre before your pieces run out of room.",
        "No hurry. We have the whole board.",
        "It was only ever a matter of time.",
        "You broke free. I should have seen it.",
        "Neither of us would budge.",
        "#334155", "diamond",
        ("queens-gambit", "queens-gambit-slav", "queens-gambit-taken", "english", "london-knight"),
        ("french", "caro-kann", "e5-lopez", "e5-italian", "e5-ponziani-knight", "d4-nimzo", "d4-slav")),
    Bot("orrin", "Orrin", "Calculates everything twice and rarely blinks.", 2000, 2010,
        STYLES["allrounder"],
        "Every loose piece and slow move costs you. Check its forcing replies before you let go of a piece.",
        "I've been looking forward to this.",
        "You made me work for it.",
        "Excellent. I'll be thinking about that for a while.",
        "Held. That's no small thing.",
        "#0f766e", "hexagon",
        ("ruy-lopez", "italian", "open-sicilian", "french-main", "caro-advance", "queens-gambit",
         "queens-gambit-slav"),
        (*OPEN_GAME, "sicilian", "d4-nimzo", "d4-kings-indian", "d4-declined")),
    Bot("vesper", "Vesper", "Stockfish on a short leash. Plays about as well as a chess master.", 2400, 0,
        STYLES["engine"],
        "Play solid moves and see how long you can stay level. Reaching an equal endgame is a real achievement.",
        "Good evening. Take your time.",
        "Thank you for the game.",
        "Remarkable. Save that one.",
        "A draw with me is something to be proud of.",
        "#4338ca", "star",
        ("ruy-lopez", "italian", "queens-gambit", "english", "open-sicilian"),
        (*OPEN_GAME, "sicilian", "d4-nimzo", "d4-kings-indian"),
        level="expert"),
    Bot("fathom", "Fathom", "Stockfish at full strength, stronger than any human player.", 3200, 0,
        STYLES["engine"],
        "Nobody beats it. Play it to see what perfect punishment looks like, then try a take-back.",
        "Ready when you are.",
        "Good game.",
        "That shouldn't be possible. Well done.",
        "A draw. Very few can say that.",
        "#0f172a", "star",
        level="max"),
)

BOTS_BY_ID = {bot.id: bot for bot in BOTS}
DEFAULT_BOT = "wren"

# The settings before there were bots (levels.py), still used by saved games and by the page's stored choice, and
# the bot nearest to each.
LEVEL_BOTS = {
    "beginner": "wren",
    "novice": "ember",
    "casual": "kestrel",
    "club": "marlow",
    "strong": "orrin",
    "expert": "vesper",
    "max": "fathom",
}


def find_bot(id: str) -> Bot | None:
    """The bot with this id, or the one that took over from an old level id ("casual")."""
    return BOTS_BY_ID.get(LEVEL_BOTS.get(id, id))


# Openings the student can ask to practise: a bot steered into one plays its side of these moves (choose_move's
# `opening`), then carries on by itself. By the side the student plays.
PRACTICE = {
    "white": ("ponziani", "italian", "scotch", "ruy-lopez", "vienna", "kings-gambit", "london", "queens-gambit"),
    "black": ("e5-italian", "e5-lopez", "e5-scotch", "french", "caro-kann", "scandinavian", "sicilian", "d4-declined",
              "d4-slav", "d4-kings-indian"),
}


def practice_openings() -> list[dict[str, Any]]:
    """The openings in PRACTICE for the page to offer: id, name, the student's side, and the moves (UCI)."""
    return [
        {"id": key, "name": PRACTICE_NAMES.get(key, OPENINGS[key][0]), "side": side, "moves": list(_opening_moves(key))}
        for side, keys in PRACTICE.items() for key in keys
    ]


# Where the opening list's own name wouldn't say what the student is choosing.
PRACTICE_NAMES = {
    "london": "London System", "queens-gambit": "Queen's Gambit", "e5-italian": "Italian Game (1...e5)",
    "e5-lopez": "Ruy Lopez (1...e5)", "e5-scotch": "Scotch Game (1...e5)",
}


# -------------------------------------------------------------------------------- noticing things

# How hard each thing is to see: the skill at which a bot sees it half the time. Tuned with
# tools/calibrate_bots.py so that the errors look right at each rating.
SEE_FREE_PIECE = -300  # a capture that simply wins material
SEE_FREE_PAWN = 150
SEE_MATE = (-400, 1000, 1500, 1900)  # its own checkmate in 1, 2, 3, and more moves
SEE_WIN_LATER = (1000, 1550)  # a move that wins material next move (a fork, say), and later than that
SEE_LEFT_THERE = 150  # the piece it's moving can be taken where it's going
SEE_IGNORED = 250  # one of its pieces was already attacked, and this move doesn't help
SEE_UNGUARDED = 600  # this move stops guarding something, or opens a line to it
SEE_MATED = (450, 1100, 1600)  # the opponent's checkmate in 1, 2, and more moves
SEE_LOSS_LATER = (950, 1500)  # it loses material a move later (to a fork, say), and later than that
SEE_STALEMATE = 400  # it throws away the win with a stalemate or a repetition
SEE_POSITION = 1500  # it's simply a worse move, for no reason that comes down to a piece
# How gradually noticing improves with skill.
SPREAD = 260
# Each extra capture available on the board, beyond a few, makes everything a little harder to see.
BUSY_AFTER, BUSY_COST = 4, 25

# A move is only worse "for a reason" from this many pawns down; anything less is a matter of taste.
REASON_MIN = 0.8
# Scores are kept within this many pawns, with checkmates above them.
MOST = 15.0


def _chance(skill: float, difficulty: float) -> float:
    return 1 / (1 + math.exp((difficulty - skill) / SPREAD))


def _fade(skill: float, weak: float, strong: float) -> float:
    """A quantity that goes from `weak` at skill 300 to `strong` at skill 2000 (and on below 300), fastest at first."""
    t = min(1.0, (skill - 300) / 1700)
    return weak * (strong / weak) ** t


class _Eyes:
    """What a bot notices this turn. Each thing is decided once, however many moves it matters to: a bot that
    has missed the threat to its knight misses it whatever it's thinking of playing."""

    def __init__(self, bot: Bot, busy: int, rng: random.Random):
        self.bot, self.rng = bot, rng
        self.cost = BUSY_COST * max(0, busy - BUSY_AFTER)
        self._seen: dict[tuple, bool] = {}

    def see(self, what: tuple, difficulty: float, own_chance: bool = False, least: float = 0.0) -> bool:
        """Whether the bot notices `what`. `least`: how likely that is for even the weakest."""
        if what not in self._seen:
            skill = self.bot.skill + (self.bot.style.chances if own_chance else self.bot.style.danger)
            self._seen[what] = self.rng.random() < max(least, _chance(skill, difficulty + self.cost))
        return self._seen[what]

    def sees_mate(self, move: chess.Move, moves: int = 1, bare_king: bool = False) -> bool:
        hard = SEE_MATE[min(moves, len(SEE_MATE)) - 1]
        # Hunting a bare king is something people learn as a drill.
        return self.see(("mate", move), hard - (600 if bare_king else 0), True, 0.7 if moves == 1 else 0.0)

    def sees_free(self, square: chess.Square, worth: int) -> bool:
        """Whether it notices that it can win something worth this much by capturing on `square`."""
        hard = (SEE_FREE_PIECE if worth >= 3 else SEE_FREE_PAWN) - 20 * worth
        return self.see(("take", square), hard, True, 0.75 if worth >= 5 else 0.5 if worth >= 3 else 0.0)


def _exchange(board: chess.Board, square: chess.Square, side: chess.Color) -> int:
    """What `side` wins by capturing on `square`, in pawns, if both sides swap off sensibly there."""
    victim = board.piece_type_at(square)
    if victim is None or board.color_at(square) == side or victim == chess.KING:
        return 0
    b = board.copy(stack=False)
    b.turn = side
    return _swap(b, square)


def _swap(b: chess.Board, square: chess.Square) -> int:
    takers = sorted(b.attackers(b.turn, square), key=lambda s: PIECE_VALUES.get(b.piece_type_at(s), 100))
    for taker in takers:
        move = chess.Move(taker, square)
        if b.piece_type_at(taker) == chess.PAWN and chess.square_rank(square) in (0, 7):
            move.promotion = chess.QUEEN
        if b.is_legal(move):
            taken = PIECE_VALUES[b.piece_type_at(square)]
            b.push(move)
            won = taken - _swap(b, square)
            b.pop()
            return max(0, won)
    return 0


def _taken(board: chess.Board, move: chess.Move) -> int:
    """The value of what `move` captures, plus what a promotion gains."""
    if board.is_en_passant(move):
        value = 1
    else:
        value = PIECE_VALUES.get(board.piece_type_at(move.to_square), 0) if board.is_capture(move) else 0
    return value + (PIECE_VALUES[move.promotion] - 1 if move.promotion else 0)


# ---------------------------------------------------------------------- the moves that catch the eye

HOME_MINORS = {
    chess.WHITE: chess.BB_B1 | chess.BB_G1 | chess.BB_C1 | chess.BB_F1,
    chess.BLACK: chess.BB_B8 | chess.BB_G8 | chess.BB_C8 | chess.BB_F8,
}
OPENING_MOVES = 12  # the opening, for "develop your pieces" purposes


def _is_endgame(board: chess.Board) -> bool:
    pieces = sum(
        PIECE_VALUES[t] * chess.popcount(board.pieces_mask(t, c))
        for t in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) for c in chess.COLORS
    )
    return pieces <= 26


def _centre_distance(square: chess.Square) -> float:
    return max(abs(chess.square_file(square) - 3.5), abs(chess.square_rank(square) - 3.5))


@dataclass(frozen=True)
class _Look:
    """A move at first glance."""

    appeal: float  # how natural it feels, in pawns, whatever the bot's style
    taste: float  # what the bot's style adds
    taken: int  # the value of what it captures
    wins: int  # what that comes to after the obvious recaptures (negative for a bad swap)
    mates: bool


def _first_look(board: chess.Board, move: chess.Move, bot: Bot, endgame: bool) -> _Look:
    side, style = board.turn, bot.style
    piece = board.piece_type_at(move.from_square)
    forward = 1 if side == chess.WHITE else -1
    from_rank = chess.square_rank(move.from_square)
    rank, file = chess.square_rank(move.to_square), chess.square_file(move.to_square)
    advance = (rank - from_rank) * forward
    opening = board.fullmove_number <= OPENING_MOVES and not endgame
    was_hit = board.is_attacked_by(not side, move.from_square)
    taken = _taken(board, move)

    after = board.copy(stack=False)
    after.push(move)
    wins = taken - (_exchange(after, move.to_square, not side) if taken else 0)
    check = after.is_check()
    appeal = taste = 0.0

    if board.is_castling(move):
        appeal += 1.1
    elif piece == chess.KING and not endgame:
        appeal -= 1.2 if not taken else 0.3
    elif opening and not taken:
        if piece in (chess.KNIGHT, chess.BISHOP):
            if HOME_MINORS[side] & chess.BB_SQUARES[move.from_square]:
                appeal += 0.6 if 0 < file < 7 else 0.1
                appeal += 0.25 if piece == chess.KNIGHT and file in (2, 5) else 0.0
            elif not was_hit:
                appeal -= 0.35
        elif piece == chess.QUEEN:
            appeal -= 0.4
            taste += style.queen
        elif piece == chess.ROOK:
            appeal -= 0.4
    if piece == chess.PAWN and not taken:
        if opening:
            appeal += 0.55 if file in (3, 4) and rank in (3, 4) else 0.1 if file in (2, 3, 4, 5) else -0.15
        king = board.king(side)
        if not endgame and abs(file - chess.square_file(king)) <= 1 and king in (
            chess.G1, chess.H1, chess.C1, chess.B1, chess.G8, chess.H8, chess.C8, chess.B8
        ):
            appeal -= 0.3
        if endgame:
            appeal += 0.15 + 0.12 * (rank if side == chess.WHITE else 7 - rank)
        taste += style.pawns
    if endgame and piece == chess.KING:
        appeal += 0.3 * (_centre_distance(move.from_square) - _centre_distance(move.to_square))
    elif piece not in (chess.PAWN, chess.KING) and advance < 0 and not was_hit and not taken:
        appeal -= 0.3  # going backwards doesn't come naturally
    if move.promotion:
        appeal += 1.0 if move.promotion == chess.QUEEN else -4.0

    if taken:
        appeal += 0.15 if wins == 0 else 0.4 if wins > 0 else -0.2
        if wins > 0:
            taste += style.grab
        elif wins == 0:
            taste += style.trade
        if board.move_stack and board.peek().to_square == move.to_square and wins >= 0:
            appeal += 1.0  # taking back
    if check:
        appeal += 0.25
        taste += style.checks
    if len(board.move_stack) >= 2:
        last = board.move_stack[-2]
        if last.to_square == move.from_square and last.from_square == move.to_square and not was_hit:
            appeal -= 0.7  # straight back where it came from

    # Attacking something worth more than the piece itself, or that nobody guards.
    for target in after.attacks(move.to_square) & after.occupied_co[not side]:
        value = PIECE_VALUES.get(after.piece_type_at(target), 0)
        if value > PIECE_VALUES.get(piece, 100) or (value > 1 and not after.is_attacked_by(not side, target)):
            appeal += 0.25
            taste += style.attack
            break
    enemy_king = board.king(not side)
    closer = chess.square_distance(move.from_square, enemy_king) - chess.square_distance(move.to_square, enemy_king)
    if piece != chess.KING and not endgame:
        taste += style.attack * 0.3 * max(-1, min(2, closer))
    return _Look(appeal, taste, taken, wins, check and after.is_checkmate())


# How many moves a bot thinks about.
def _considered(skill: float) -> int:
    return round(max(3.0, min(12.0, 4 + (skill - 300) / 200)))


def _depth(skill: float) -> int:
    """How deep the engine looks for the truth. Deeper only helps bots that would see that far."""
    return 6 if skill < 900 else 8 if skill < 1700 else 10


# The first glance at every move: enough for the engine to see what's plainly wrong with it.
GLANCE_DEPTH = 3


def _pawns(score: chess.engine.Score) -> float:
    """The engine's score in pawns. Checkmates come above everything else, and the quicker the better."""
    mate = score.mate()
    if mate is not None:
        size = MOST + 15 - min(10, abs(mate)) * 0.5
        return size if score > chess.engine.Cp(0) else -size
    return max(-MOST, min(MOST, score.score() / 100))


def _swing(board: chess.Board, moves: Sequence[chess.Move], side: chess.Color, direction: int) -> int | None:
    """How many plies into `moves` the material goes `side`'s way (direction 1) or against it (-1), and stays."""
    b = board.copy(stack=False)
    start = material_balance(b, side)
    at = None
    for ply, move in enumerate(moves):
        b.push(move)
        if (material_balance(b, side) - start) * direction >= 1:
            at = ply if at is None else at
        else:
            at = None
    return at


# ------------------------------------------------------------------------------- choosing a move


def _judge(board: chess.Board, lines: Sequence[Line], looks: dict[chess.Move, _Look], eyes: _Eyes) -> dict[chess.Move, float]:
    """How good each move in `lines` looks to the bot, in pawns: the engine's verdict, less what it misses."""
    side = board.turn
    values = {line.move: _pawns(line.score) for line in lines}

    # The good things it misses: a checkmate, a win of material.
    plain = [v for v in values.values() if v < MOST]
    for line in lines:
        move, look = line.move, looks[line.move]
        mate = line.score.mate()
        if mate is not None and mate > 0:
            if not eyes.sees_mate(move, mate, bare_king=len(board.piece_map()) <= 5):
                values[move] = max(plain) if plain else MOST - 0.2 * min(20, mate)
            continue
        if look.wins >= 1 and not eyes.sees_free(move.to_square, look.wins):
            values[move] -= look.wins
        later = material_change(board, line.pv, side) - max(0, look.wins)
        if later >= 1:
            ply = _swing(board, line.pv, side, 1)
            hard = SEE_WIN_LATER[0 if ply is not None and ply <= 2 else 1]
            if not eyes.see(("win", move), hard, own_chance=True):
                values[move] -= later

    # What the position is worth when nothing special happens, going by its best move.
    par = max(values[m] - max(0, looks[m].wins) for m in values)

    # The bad things it misses: the move then looks as good as it did at a glance.
    for line in lines:
        move, look = line.move, looks[line.move]
        if par + max(0, look.wins) - values[move] < REASON_MIN:
            continue
        what, hard, glance = _problem(board, line, look)
        if not eyes.see(what, hard):
            values[move] = max(values[move], par + glance)
    return values


def _problem(board: chess.Board, line: Line, look: _Look) -> tuple[tuple, float, float]:
    """What's wrong with the move `line` starts with: (what there is to see, how hard that is to see, and what the
    move seems to win to someone who doesn't see it)."""
    move, side = line.move, board.turn
    after = board.copy()
    after.push(move)
    glance = float(max(0, look.wins))
    if after.is_stalemate() or after.is_repetition(2):
        return ("stalemate", move), SEE_STALEMATE, glance
    reply = line.pv[1] if len(line.pv) > 1 else None
    mate = line.score.mate()
    if mate is not None and mate < 0:
        return ("mated", reply), SEE_MATED[min(-mate, len(SEE_MATED)) - 1], glance
    if reply is None:
        return ("worse", move), SEE_POSITION, glance

    # A quiet reply is harder to foresee than a capture or a check.
    quiet = 0 if after.is_capture(reply) or after.gives_check(reply) else 150
    ply = _swing(after, line.pv[1:], side, -1)
    square = reply.to_square
    if ply is None:
        if look.wins < 0:  # a swap that doesn't pay
            return ("left", move), SEE_LEFT_THERE, float(look.taken)
        return ("worse", move), SEE_POSITION, glance
    if ply == 0 and after.piece_type_at(square):
        value = PIECE_VALUES[after.piece_type_at(square)]
        size = 300 if value == 1 else -150 if value == 9 else 0
        # Long moves are easy to overlook.
        size += 80 if chess.square_distance(reply.from_square, square) >= 4 else 0
        if square == move.to_square:
            return ("left", move), SEE_LEFT_THERE + size, float(look.taken)
        if board.is_attacked_by(not side, square) and move.from_square not in board.attackers(side, square):
            return ("ignored", square), SEE_IGNORED + size, glance
        return ("unguarded", move), SEE_UNGUARDED + size, glance
    return ("later", reply), SEE_LOSS_LATER[0 if ply <= 2 else 1] + quiet, glance


def _book_moves(board: chess.Board, bot: Bot, opening: Sequence[str] | None) -> list[chess.Move]:
    """The moves of the bot's openings that carry on the game so far, or of `opening` (UCI) if the student has
    chosen one to practise."""
    if board.root().fen() != chess.STARTING_FEN:
        return []
    played = tuple(move.uci() for move in board.move_stack)
    n = len(played)
    if opening and n < len(opening) and tuple(opening[:n]) == played:
        return [move] if (move := chess.Move.from_uci(opening[n])) in board.legal_moves else []
    lines = [_opening_moves(key) for key in (bot.white if board.turn == chess.WHITE else bot.black)]
    return [chess.Move.from_uci(line[n]) for line in lines if len(line) > n and line[:n] == played]


async def choose_move(
    engines: EngineService,
    board: chess.Board,
    bot: Bot,
    rng: random.Random | None = None,
    opening: Sequence[str] | None = None,
) -> chess.Move:
    """The move `bot` plays on `board`. The game must not be over.

    `rng` makes it repeatable. `opening` (UCI moves from the start) is a line the student wants to practise: the
    bot plays its side of it for as long as the game follows it.
    """
    rng = rng or random.Random()
    book = _book_moves(board, bot, opening)
    if book:
        return rng.choice(book)
    if bot.level:
        return await engines.play(board, LEVELS_BY_ID[bot.level])
    legal = list(board.legal_moves)
    if len(legal) == 1:
        return legal[0]

    endgame = _is_endgame(board)
    looks = {move: _first_look(board, move, bot, endgame) for move in legal}
    eyes = _Eyes(bot, sum(1 for look in looks.values() if look.taken), rng)
    for move, look in looks.items():
        if look.mates and eyes.sees_mate(move):
            return move

    sway = min(1.0, _fade(bot.skill, 1.0, 0.25))
    considered = await _catch_the_eye(engines, board, bot, looks, eyes, sway, rng)
    if len(considered) == 1:
        return considered[0]
    lines = await engines.look(board, _depth(bot.skill), considered)
    values = _judge(board, lines, looks, eyes)
    par = max(values.values())
    slip = _fade(bot.skill, 0.7, 0.12)

    def score(move: chess.Move) -> float:
        look, value = looks[move], values[move]
        if bot.style.gamble and 0.3 <= par - value <= 1.6:
            value += bot.style.gamble * min(1.0, par - value)
        return value + sway * (look.appeal + look.taste) + rng.gauss(0, slip)

    return max(values, key=score)


async def _catch_the_eye(
    engines: EngineService,
    board: chess.Board,
    bot: Bot,
    looks: dict[chess.Move, _Look],
    eyes: _Eyes,
    sway: float,
    rng: random.Random,
) -> list[chess.Move]:
    """The few moves the bot thinks about: natural ones, captures, and more and more the ones that are actually
    good, the stronger it is."""
    count = _considered(bot.skill)
    if len(looks) <= count:
        return list(looks)
    side = board.turn
    # Its own pieces that are about to be taken, if it has noticed.
    in_danger = [
        square for square in chess.SquareSet(board.occupied_co[side])
        if board.is_attacked_by(not side, square) and _exchange(board, square, not side) >= 2
        and eyes.see(("ignored", square), SEE_IGNORED)
    ]
    glances = {line.move: _pawns(line.score) for line in await engines.look(board, GLANCE_DEPTH)}
    best = max(glances.values())
    trust = _fade(bot.skill, 0.12, 0.9)

    def pull(move: chess.Move) -> float:
        look = looks[move]
        pull = look.appeal + sway * look.taste + rng.gauss(0, 0.4)
        pull += trust * max(-4.0, glances.get(move, best - 4) - best)
        if look.wins >= 1 and eyes.sees_free(move.to_square, look.wins):
            pull += 1 + 0.4 * look.wins
        if move.from_square in in_danger:
            pull += 1.0
        return pull

    return sorted(looks, key=pull, reverse=True)[:count]


# ------------------------------------------------------------------- the student's playing rating

# Coached games don't count: there, a mistake can be taken back.
RATED_MODES = frozenset({"graded", "unassisted"})
# The Glicko system: a rating, and how unsure we are of it (`spread`, in rating points). The less sure, the
# faster it moves, so it finds the student's level in a few games and then settles.
START_RATING = 800
START_SPREAD = 300.0
MIN_SPREAD = 70.0
# How much less sure we get for each day without a game.
DAILY_DRIFT = 6.0
# The bots' own ratings are approximate too.
BOT_SPREAD = 80.0
_Q = math.log(10) / 400
RATING_VERSION = 1
Result = Literal["win", "loss", "draw"]


def expected_score(rating: float, opponent: float) -> float:
    """What a player scores per game on average: 0.5 is an even match, 0.75 is winning three in four."""
    return 1 / (1 + 10 ** ((opponent - rating) / 400))


def _glicko(rating: float, spread: float, opponent: float, score: float) -> tuple[float, float]:
    g = 1 / math.sqrt(1 + 3 * (_Q * BOT_SPREAD / math.pi) ** 2)
    e = 1 / (1 + 10 ** (-g * (rating - opponent) / 400))
    weight = 1 / spread**2 + (_Q * g) ** 2 * e * (1 - e)
    return rating + _Q / weight * g * (score - e), max(MIN_SPREAD, math.sqrt(1 / weight))


@dataclass(frozen=True)
class Suggestion:
    bot: Bot
    chance: float  # what the student can expect to score against it, 0-1
    reason: str


@dataclass(frozen=True)
class PlayedGame:
    """A finished game against a bot, from the student's point of view."""

    id: str  # the page's own name for it
    at: str
    bot: str
    bot_rating: int
    result: Result
    side: Literal["white", "black"]
    mode: str
    rated: bool  # whether it counted towards the student's rating
    before: int  # that rating before the game, and after it
    after: int
    counted: bool = True  # whether it goes in the record against the bot


class PlayRating:
    """The student's games against the bots, and the rating that comes from them, in progress/play.json.

    Every finished game is kept, for the record against each bot. Only graded and unassisted ones from the normal
    starting position move the rating: in a coached game a mistake can be taken back, and a set position may start
    out good for one side. One that was set up on the board, rather than reached by moves, isn't in the record against
    the bot either.
    """

    def __init__(self, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.path, self.clock = path, clock
        self._start, self._rating, self._spread, self.games = opened(path, {}, self._read)

    @staticmethod
    def _read(data: dict[str, Any]) -> tuple[int, float, float, list[PlayedGame]]:
        games = [fill(PlayedGame, game) for game in data.get("games", [])]
        for game in games:
            datetime.fromisoformat(game.at)  # a damaged time shows up now rather than after the next game
        start = int(data.get("start", START_RATING))
        return start, float(data.get("rating", start)), float(data.get("spread", START_SPREAD)), games

    @property
    def rating(self) -> int:
        return round(self._rating)

    @property
    def settled(self) -> bool:
        """Whether there have been enough games for the rating to mean much."""
        return self._spread <= 110

    @property
    def rated(self) -> list[PlayedGame]:
        return [game for game in self.games if game.rated]

    def summary(self) -> dict[str, Any]:
        rated = self.rated
        return {
            "rating": self.rating,
            "settled": self.settled,
            "best": max((game.after for game in rated), default=None),
            "games": len(rated),
        }

    def against(self, bot_id: str) -> dict[str, int]:
        """The student's wins, losses and draws against a bot, coached games included."""
        results = [game.result for game in self.games if game.bot == bot_id and game.counted]
        return {"wins": results.count("win"), "losses": results.count("loss"), "draws": results.count("draw")}

    def start_at(self, rating: int) -> bool:
        """Start from the student's own idea of their level. Only before their first rated game."""
        if self.rated:
            return False
        self._start = max(100, min(3000, rating))
        self._rating = float(self._start)
        self._save()
        return True

    def find(self, game_id: str) -> PlayedGame | None:
        """The record of a game that's been recorded before."""
        return next((game for game in reversed(self.games) if game.id == game_id), None)

    def record(self, game_id: str, bot: Bot, result: Result, side: Literal["white", "black"], mode: str,
               set_position: bool = False, counted: bool = True) -> PlayedGame:
        """Add a finished game, and return its record. The same game (`game_id`) twice changes nothing. Without
        `counted`, it's left out of the wins and losses against the bot."""
        if again := self.find(game_id):
            return again
        now = self.clock()
        before = self.rating
        rated = mode in RATED_MODES and not set_position
        if rated:
            spread = self._spread
            if earlier := self.rated:
                days = max(0.0, (now - datetime.fromisoformat(earlier[-1].at)).total_seconds() / 86400)
                spread = min(START_SPREAD, math.sqrt(spread**2 + DAILY_DRIFT**2 * days))
            score = {"win": 1.0, "draw": 0.5, "loss": 0.0}[result]
            self._rating, self._spread = _glicko(self._rating, spread, bot.rating, score)
            self._rating = max(100.0, self._rating)
        game = PlayedGame(game_id, iso(now), bot.id, bot.rating, result, side, mode, rated, before, self.rating,
                          counted)
        self.games.append(game)
        self._save()
        return game

    def _save(self) -> None:
        write_json(self.path, {
            "version": RATING_VERSION, "start": self._start, "rating": round(self._rating, 1),
            "spread": round(self._spread, 1), "games": [asdict(game) for game in self.games],
        })

    def suggest(self) -> Suggestion:
        """The next opponent: an even match, a little stronger after a win and a little weaker after two losses.
        Not the same one three times running if another is about as close."""
        rated = self.rated
        recent = [game.result for game in rated[-2:]]
        won = recent[-1:] == ["win"]
        lost_twice = recent == ["loss", "loss"]
        target = self._rating + (60 if won else -80 if lost_twice else 0)
        last = [game.bot for game in self.games[-2:]]
        tired_of = last[0] if len(last) == 2 and last[0] == last[1] else None

        def distance(bot: Bot) -> float:
            return abs(bot.rating - target) + (120 if bot.id == tired_of else 0)

        bot = min(BOTS, key=distance)
        if not rated:
            reason = "A good first game to find your level."
        elif won and bot.rating > self._rating:
            reason = "You won your last rated game, so here's someone a little stronger."
        elif lost_twice and bot.rating < self._rating:
            reason = "Two tough games in a row, so here's someone a little easier."
        else:
            reason = "Close to your rating, so it could go either way."
        return Suggestion(bot, round(expected_score(self._rating, bot.rating), 2), reason)
