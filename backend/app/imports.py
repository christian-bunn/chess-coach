"""Bringing in the student's own games from Chess.com, Lichess or a PGN, to be analysed (background.py).

Everything ends up as PGN text read by one parser: Chess.com and Lichess both send a game's PGN, which has the
players, the result, the opening and the clock times. This is the only part of the app that goes online, and only
when the student asks. What comes back, or is pasted, is somebody else's text: it's size-limited, only a few known
headers are kept, and nothing in it is ever used as an address to fetch or a file name.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlsplit

import chess
import chess.pgn

from . import openings
from .storage import iso

Side = Literal["white", "black"]
Outcome = Literal["win", "loss", "draw"]
# Both sites' names for how fast a game is, put on one scale.
SPEEDS = ("bullet", "blitz", "rapid", "classical", "daily")

USER_AGENT = "chess-coach-local/1.0"
TIMEOUT = 20.0  # seconds without an answer
MAX_BYTES = 32_000_000  # per request; a very busy month on Chess.com is a few MB
MAX_PGN_CHARS = 5_000_000  # pasted text
MAX_GAMES = 500  # in one import
MAX_PLIES = 600
MIN_PLIES = 4  # anything shorter was abandoned before it began
MAX_MONTHS = 36  # how far back to look on Chess.com, one request a month
MAX_TEXT = 80  # characters kept of a name or a header
MAX_FEN = 100  # and of a position, which can be a little longer

# A name on either site. Nothing in it can change the address it's put into.
_USERNAME = re.compile(r"[A-Za-z0-9_-]{2,30}")


class ImportProblem(Exception):
    """Why an import didn't work, in words for the student."""


@dataclass
class ImportedGame:
    """One finished game by the ordinary rules, from the student's side."""

    id: str  # made from the players, the date and the moves, so the same game is the same id wherever it came from
    source: Literal["chess.com", "lichess", "pgn"]
    url: str | None  # the game's page on Chess.com or Lichess
    played_at: str | None  # ISO, UTC
    color: Side
    outcome: Outcome | None  # None when the PGN doesn't say
    ended: str | None  # "checkmate", "resignation", "time", "abandoned", "stalemate", "repetition", ...
    result: str | None  # how it ended, as a sentence
    opponent: str
    opponent_rating: int | None
    rating: int | None  # the student's
    time_control: str | None  # "600" or "180+2" (seconds, plus seconds a move)
    speed: str | None  # one of SPEEDS
    opening: str | None  # named from our own list (openings.py), so it's the same whichever site it came from
    eco: str | None
    moves: list[str]  # UCI
    clocks: list[float | None] | None  # seconds the player had left after each move
    fen: str | None = None  # the position it began from, if that was set up
    player: str | None = None  # the name on the student's side, as the game gives it: in a game from a PGN file that
    #                            may be somebody else, whose moves the student wants to go through


@dataclass
class UnclearGame:
    """A pasted game where we can't tell which side was the student's."""

    white: str
    black: str
    played_at: str | None


@dataclass
class ImportResult:
    games: list[ImportedGame] = field(default_factory=list)  # new ones, the newest first
    duplicates: int = 0  # already imported
    skipped: Counter[str] = field(default_factory=Counter)  # reason -> games: see text()
    unclear: list[UnclearGame] = field(default_factory=list)
    note: str | None = None  # anything else the student should know

    def text(self) -> str:
        """What happened, in a sentence or two."""
        parts = [f"{_count(len(self.games), 'new game')}." if self.games else "No new games."]
        if self.duplicates:
            parts.append(f"{_count(self.duplicates, 'game')} you already had.")
        reasons = {
            "variant": "not standard chess", "unfinished": "not finished", "short": "too short to learn from",
            "unreadable": "couldn't be read", "position": "from a position that can't come up in a game",
        }
        if self.skipped:
            parts.append("Left out: " + ", ".join(f"{n} {reasons[why]}" for why, n in self.skipped.items()) + ".")
        if self.unclear:
            parts.append(f"{_count(len(self.unclear), 'game')} where we need to know which side you were.")
        if self.note:
            parts.append(self.note)
        return " ".join(parts)


def _count(n: int, thing: str) -> str:
    return f"{n} {thing}{'' if n == 1 else 's'}"


# ------------------------------------------------------------------------------------- reading PGN


@dataclass
class _Raw:
    """A game as the PGN has it, before it's from anyone's side."""

    headers: dict[str, str]
    moves: list[str]
    clocks: list[float | None]
    board: chess.Board  # the final position
    problem: str | None  # why it can't be used
    fen: str | None  # the position it began from, if that was set up


_HEADERS = frozenset({
    "White", "Black", "Result", "Date", "UTCDate", "UTCTime", "WhiteElo", "BlackElo", "TimeControl", "Termination",
    "Link", "Site", "Variant", "FEN",
})
# The names for the ordinary rules. The last is Lichess's, for a game from a position that was set up.
_STANDARD = frozenset({"", "standard", "chess", "from position"})
_RESULTS = {"1-0": "white", "0-1": "black", "1/2-1/2": None}


def _clean(text: str, limit: int = MAX_TEXT) -> str:
    """A header's text, fit to show: one line, no control characters, not too long."""
    return "".join(c for c in text if c.isprintable()).strip()[:limit]


class _Reader(chess.pgn.BaseVisitor[_Raw]):
    """Reads only the moves played (not variations), the clock times, and the headers we use."""

    def begin_game(self) -> None:
        self.headers: dict[str, str] = {}
        self.moves: list[str] = []
        self.clocks: list[float | None] = []
        self.board = chess.Board()
        self.fen: str | None = None
        self.problem: str | None = None

    def visit_header(self, tagname: str, tagvalue: str) -> None:
        if tagname in _HEADERS:
            self.headers[tagname] = _clean(tagvalue, MAX_FEN if tagname == "FEN" else MAX_TEXT)

    def end_headers(self):
        if self.headers.get("Variant", "").lower() not in _STANDARD:
            self.problem = "variant"
        elif fen := self.headers.get("FEN"):
            try:
                board = chess.Board(fen)
            except ValueError:
                board = None
            if board is None or not board.is_valid():
                self.problem = "position"
            elif board.fen() != chess.STARTING_FEN:  # some programs write out the normal start too
                self.fen = board.fen()
        return chess.pgn.SKIP if self.problem else None

    def begin_variation(self):
        return chess.pgn.SKIP

    def begin_parse_san(self, board: chess.Board, san: str):
        if len(self.moves) >= MAX_PLIES:
            self.problem = "unreadable"
        return chess.pgn.SKIP if self.problem else None

    def visit_move(self, board: chess.Board, move: chess.Move) -> None:
        if not move:  # "--", a pass: used in notes, never in a game
            self.problem = "unreadable"
            return
        self.moves.append(move.uci())
        self.clocks.append(None)

    def visit_comment(self, comment) -> None:
        if self.clocks:
            text = comment if isinstance(comment, str) else " ".join(comment)
            clock = chess.pgn.Comment.from_pgn(text).clock
            if clock is not None:
                self.clocks[-1] = round(clock, 1)

    def visit_board(self, board: chess.Board) -> None:
        self.board = board

    def visit_result(self, result: str) -> None:
        self.headers.setdefault("Result", result)

    def handle_error(self, error: Exception) -> None:
        self.problem = self.problem or "unreadable"

    def result(self) -> _Raw:
        # From a set position, a mate in two is a whole game.
        mated = bool(self.moves) and self.board.is_checkmate()
        if not self.problem and len(self.moves) < MIN_PLIES and not mated:
            self.problem = "short"
        return _Raw(self.headers, self.moves, self.clocks, self.board, self.problem, self.fen)


def _read_pgn(text: str) -> Iterator[_Raw]:
    handle = io.StringIO(text)
    while (raw := chess.pgn.read_game(handle, Visitor=_Reader)) is not None:
        yield raw


def _played_at(headers: dict[str, str]) -> str | None:
    """When it was played. With only a date, that day at noon here, so it stays on that day."""
    day = headers.get("UTCDate") or headers.get("Date") or ""
    try:
        if "UTCDate" in headers and "UTCTime" in headers:
            return iso(datetime.strptime(f"{day} {headers['UTCTime']}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=UTC))
        return iso(datetime.strptime(day, "%Y.%m.%d").replace(hour=12).astimezone())
    except (ValueError, OverflowError, OSError):  # "????.??.??", or a date no clock has shown
        return None


def _rating(text: str | None) -> int | None:
    digits = (text or "").rstrip("?")
    return int(digits) if digits.isascii() and digits.isdigit() and 0 < int(digits[:6]) < 4000 else None


def _time_control(text: str | None) -> tuple[str | None, str | None]:
    """A PGN's TimeControl as ("180+2", its speed). Lichess's scale: the time for a 40-move game."""
    if re.fullmatch(r"1/\d{1,8}", text or ""):
        return None, "daily"
    found = re.fullmatch(r"(\d{1,6})(?:\+(\d{1,4}))?", text or "")
    if not found:
        return None, None
    base, increment = int(found[1]), int(found[2] or 0)
    total = base + 40 * increment
    speed = "bullet" if total < 180 else "blitz" if total < 480 else "rapid" if total < 1500 else "classical"
    return f"{base}+{increment}" if increment else str(base), speed


_ENDINGS = (  # words in a PGN's Termination -> how it ended
    ("insufficient", "insufficient"), ("resign", "resignation"), ("checkmate", "checkmate"), ("on time", "time"),
    ("time forfeit", "time"), ("repetition", "repetition"), ("stalemate", "stalemate"), ("50", "fifty"),
    ("agreement", "agreement"), ("abandon", "abandoned"),
)


def _ended(raw: _Raw, drawn: bool) -> str | None:
    """How the game ended: from the final position if that settles it, otherwise as the PGN says."""
    board = raw.board
    if board.is_checkmate():
        return "checkmate"
    if board.is_stalemate():
        return "stalemate"
    if drawn and board.is_insufficient_material():
        return "insufficient"
    said = raw.headers.get("Termination", "").lower()
    for player in ("White", "Black"):  # "resign50 won on time"
        said = said.replace(raw.headers.get(player, "").lower() or "\n", "")
    ended = next((kind for words, kind in _ENDINGS if words in said), None)
    if ended == "checkmate" or ended == "stalemate":
        return None  # the board says otherwise
    if ended is None and drawn and board.is_repetition(3):
        return "repetition"
    return ended


_DRAWS = {
    "stalemate": "Stalemate. The game is a draw.",
    "repetition": "Draw by threefold repetition.",
    "fifty": "Draw by the 50-move rule.",
    "insufficient": "Draw: neither side has enough material left to checkmate.",
    "agreement": "Draw by agreement.",
}
_WINS = {
    "checkmate": "Checkmate. You win!",
    "resignation": "Your opponent resigned. You win!",
    "time": "Your opponent ran out of time. You win!",
    "abandoned": "Your opponent left the game. You win!",
}
_LOSSES = {
    "checkmate": "Checkmate. Your opponent wins this one.",
    "resignation": "You resigned. Your opponent wins this one.",
    "time": "You ran out of time. Your opponent wins.",
    "abandoned": "You left the game. Your opponent wins.",
}


def _sentence(outcome: Outcome | None, ended: str | None) -> str | None:
    """How it ended, in the words the app uses for its own games."""
    if outcome == "draw":
        return _DRAWS.get(ended, "The game was a draw.")
    if outcome == "win":
        return _WINS.get(ended, "You won this one.")
    return _LOSSES.get(ended, "Your opponent won this one.") if outcome == "loss" else None


_PAGE = re.compile(
    r"https://(www\.chess\.com/(?:game/)?(?:live|daily)(?:/game)?/[a-z0-9-]{1,40}|lichess\.org/(?:game/)?[A-Za-z0-9]{8,12})"
)


def _game_page(*addresses: str | None) -> str | None:
    """The first of these that really is a game's page on Chess.com or Lichess."""
    return next((a for a in addresses if a and _PAGE.fullmatch(a)), None)


def _fingerprint(raw: _Raw) -> str:
    """The same for one game wherever its PGN came from: who, which day, and the moves (and where they
    began, if that was set up: the same moves from somewhere else are another game)."""
    h = raw.headers
    parts = (h.get("White", "").lower(), h.get("Black", "").lower(), h.get("UTCDate") or h.get("Date", ""), *raw.moves)
    if raw.fen:
        parts += (raw.fen,)
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def _imported(
    raw: _Raw, color: Side, source: Literal["chess.com", "lichess", "pgn"], *, url: str | None = None,
    speed: str | None = None, ended: str | None = None,
) -> ImportedGame:
    """`raw` from the student's side. `speed` and `ended`, if the site gave them, beat what the PGN suggests."""
    h = raw.headers
    result = h.get("Result")
    if raw.board.is_checkmate():  # the board is surer than the header
        result = "0-1" if raw.board.turn == chess.WHITE else "1-0"
    outcome: Outcome | None = None
    if result in _RESULTS:
        winner = _RESULTS[result]
        outcome = "draw" if winner is None else "win" if winner == color else "loss"
    how = (_ended(raw, outcome == "draw") or ended) if outcome else None
    control, guessed = _time_control(h.get("TimeControl"))
    speed = speed or guessed
    me, them = ("White", "Black") if color == "white" else ("Black", "White")
    named = None if raw.fen else openings.opening(raw.board)
    # Correspondence clocks count days, so they say nothing about moving too fast.
    timed = speed != "daily" and any(c is not None for c in raw.clocks)
    return ImportedGame(
        id=_fingerprint(raw),
        source=source,
        url=_game_page(url, h.get("Link"), h.get("Site")),
        played_at=_played_at(h),
        color=color,
        outcome=outcome,
        ended=how,
        result=_sentence(outcome, how),
        opponent=h.get(them) or "Unknown",
        opponent_rating=_rating(h.get(f"{them}Elo")),
        rating=_rating(h.get(f"{me}Elo")),
        time_control=control,
        speed=speed,
        opening=named.name if named else None,
        eco=named.eco if named else None,
        moves=raw.moves,
        clocks=raw.clocks if timed else None,
        fen=raw.fen,
        player=h.get(me) or None,
    )


def _newest_first(result: ImportResult) -> ImportResult:
    result.games.sort(key=lambda g: g.played_at or "", reverse=True)
    return result


def _keep(result: ImportResult, game: ImportedGame, known: Collection[str], seen: set[str]) -> None:
    if game.id in known or game.id in seen:
        result.duplicates += 1
    else:
        seen.add(game.id)
        result.games.append(game)


def import_pgn(
    text: str, me: Iterable[str] = (), color: Side | None = None, known: Collection[str] = frozenset(),
    limit: int = MAX_GAMES,
) -> ImportResult:
    """Read one or many games from PGN text (pasted, or a file's contents).

    `me` are names the student plays under, to tell which side was theirs; `color` says it outright instead. With
    neither, a name that's in every one of several games is taken to be the student's. Games where it still isn't
    clear come back in `unclear`, for the page to ask. `known` are ids already imported (they're skipped, and don't
    count towards `limit`, so sending a long file again brings in the next ones).
    """
    if not text.strip():
        raise ImportProblem("There's nothing here yet. Paste a game's PGN: the moves, like 1. e4 e5 2. Nf3.")
    if len(text) > MAX_PGN_CHARS:
        raise ImportProblem("That's too much to read at once. Try a file with fewer games in it.")
    result, seen, usable, players = ImportResult(), set(), [], []
    new, limit = set(), min(limit, MAX_GAMES)
    for raw in _read_pgn(text):
        if not raw.problem and (gid := _fingerprint(raw)) not in known:
            if len(new) == limit and gid not in new:
                result.note = f"We bring in {_count(limit, 'new game')} at a time. Send this again for the rest."
                break
            new.add(gid)
        players.append({raw.headers.get(tag, "").lower() for tag in ("White", "Black")} - {"", "?"})
        if raw.problem:
            result.skipped[raw.problem] += 1
        else:
            usable.append(raw)
    if not usable and set(result.skipped) <= {"unreadable", "short"}:
        raise ImportProblem("That doesn't look like a chess game in PGN form. It should have moves like 1. e4 e5 2. Nf3.")

    names = {name.strip().lower() for name in me if name.strip()}
    if not names and color is None:
        names = _in_every_game(players)
    for raw in usable:
        white, black = raw.headers.get("White", ""), raw.headers.get("Black", "")
        sides = [side for side, name in (("white", white), ("black", black)) if name.lower() in names]
        side = color or (sides[0] if len(sides) == 1 else None)
        if side is None:
            result.unclear.append(UnclearGame(white or "White", black or "Black", _played_at(raw.headers)))
        else:
            _keep(result, _imported(raw, side, "pgn"), known, seen)
    return _newest_first(result)


def _in_every_game(players: list[set[str]]) -> set[str]:
    """The one player who's in all of the games, if there are several games and exactly one such player."""
    shared = set.intersection(*players) if len(players) > 1 else set()
    return shared if len(shared) == 1 else set()


# ------------------------------------------------------------------------------------- the two sites

# Gets an address, saying which kind of answer is wanted, and returns the body.
Fetch = Callable[[str, str], bytes]


class _StayPut(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only within the site we asked."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if (new.scheme, new.netloc) != (old.scheme, old.netloc):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class HttpProblem(Exception):
    """The site answered, but with an error status."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


def http_get(url: str, accept: str) -> bytes:
    """GET `url`. Raises HttpProblem for an error status and ImportProblem when there's no usable answer."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.build_opener(_StayPut).open(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        error.close()
        raise HttpProblem(error.code) from None
    except (OSError, http.client.HTTPException):  # no network, no such host, too slow, or cut off part-way
        raise ImportProblem("We couldn't reach the site. Check your internet connection and try again.") from None
    if len(body) > MAX_BYTES:
        raise ImportProblem("The site sent more than we can read at once. Try asking for fewer games.")
    return body


def _get(fetch: Fetch, url: str, accept: str, site: str, username: str) -> bytes:
    """`fetch`, with the site's error statuses put into words."""
    try:
        return fetch(url, accept)
    except HttpProblem as problem:
        if problem.status == 404:
            raise ImportProblem(f"{site} has no player called {username}. Check the spelling.") from None
        if problem.status in (401, 403, 410):
            raise ImportProblem(f"{site} won't share {username}'s games. The account may be closed or private.") from None
        if problem.status == 429:
            raise ImportProblem(f"{site} is asking us to slow down. Wait a minute, then try again.") from None
        raise ImportProblem(f"{site} is having trouble right now. Try again later.") from None


def _username(name: str) -> str:
    name = name.strip()
    if not _USERNAME.fullmatch(name):
        raise ImportProblem("That doesn't look like a username. Use just the name, with letters, numbers, - and _.")
    return name


def _speeds(speeds: Iterable[str] | None) -> frozenset[str]:
    wanted = frozenset(speeds or SPEEDS)
    if unknown := wanted - set(SPEEDS):
        raise ValueError(f"Unknown time controls: {sorted(unknown)}")
    return wanted


def import_chesscom(
    username: str, limit: int = 50, speeds: Iterable[str] | None = None, known: Collection[str] = frozenset(),
    fetch: Fetch = http_get,
) -> ImportResult:
    """The player's latest `limit` standard games on Chess.com, only of `speeds` if given, the newest first.

    Games already in `known` count towards the limit but aren't brought in again, so asking twice is quick. Their
    games come a month at a time, so this makes one request for the list of months and one per month it looks in.
    """
    name, wanted, limit = _username(username), _speeds(speeds), max(1, min(limit, MAX_GAMES))
    base = f"https://api.chess.com/pub/player/{name.lower()}/games"

    def get(path: str) -> dict[str, Any]:
        try:
            data = json.loads(_get(fetch, f"{base}/{path}", "application/json", "Chess.com", name))
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            raise ImportProblem("Chess.com sent something we couldn't read. Try again later.")
        return data

    # The list has full addresses. Only the year and month are taken from them, and the address is ours.
    months = [m.groups() for a in get("archives").get("archives") or []
              if isinstance(a, str) and (m := re.search(r"/(\d{4})/(\d{2})$", a))]
    if not months:
        raise ImportProblem(f"{name} hasn't played any games on Chess.com yet.")

    result, seen, looked_at = ImportResult(), set(), 0
    months.sort(reverse=True)
    for year, month in months[:MAX_MONTHS]:
        games = [g for g in get(f"{year}/{month}").get("games") or [] if isinstance(g, dict)]
        games.sort(key=lambda g: g["end_time"] if isinstance(g.get("end_time"), int) else 0, reverse=True)
        for game in games:
            if game.get("time_class") not in wanted:
                continue
            if game.get("rules") != "chess":
                result.skipped["variant"] += 1
                continue
            if looked_at == limit:
                break
            looked_at += 1
            _take(result, game, "chess.com", name, known, seen)
        if looked_at == limit:
            break
    else:
        if len(months) > MAX_MONTHS:
            result.note = f"We looked back through the last {MAX_MONTHS} months with games in them."
    return _checked(result, looked_at, name, "Chess.com")


_LICHESS_SPEEDS = {
    "bullet": ("ultraBullet", "bullet"), "blitz": ("blitz",), "rapid": ("rapid",), "classical": ("classical",),
    "daily": ("correspondence",),
}
_LICHESS_ENDINGS = {"resign": "resignation", "outoftime": "time", "timeout": "abandoned"}


def import_lichess(
    username: str, limit: int = 50, speeds: Iterable[str] | None = None, known: Collection[str] = frozenset(),
    fetch: Fetch = http_get,
) -> ImportResult:
    """The player's latest `limit` standard games on Lichess, only of `speeds` if given, the newest first, in one
    request. Games already in `known` count towards the limit but aren't brought in again."""
    name, wanted, limit = _username(username), _speeds(speeds), max(1, min(limit, MAX_GAMES))
    perfs = ",".join(perf for speed in SPEEDS if speed in wanted for perf in _LICHESS_SPEEDS[speed])
    url = (
        f"https://lichess.org/api/games/user/{name}?max={limit}&perfType={perfs}"
        "&pgnInJson=true&clocks=true&opening=true&finished=true"
    )
    body = _get(fetch, url, "application/x-ndjson", "Lichess", name)
    result, seen, looked_at = ImportResult(), set(), 0
    for line in body.decode("utf-8", "replace").split("\n")[: MAX_GAMES * 2]:
        if not line.strip():
            continue
        looked_at += 1
        try:
            game = json.loads(line)
        except (ValueError, RecursionError):
            game = None
        if not isinstance(game, dict):
            result.skipped["unreadable"] += 1
        elif game.get("variant") not in ("standard", "fromPosition"):
            result.skipped["variant"] += 1
        elif game.get("status") in ("created", "started", "aborted", "noStart"):
            result.skipped["unfinished"] += 1
        else:
            _take(result, game, "lichess", name, known, seen)
    return _checked(result, looked_at, name, "Lichess")


def _take(
    result: ImportResult, game: dict[str, Any], source: Literal["chess.com", "lichess"], name: str,
    known: Collection[str], seen: set[str],
) -> None:
    """Add one game, as a site's API describes it, to `result`."""
    pgn = game.get("pgn")
    raw = next(_read_pgn(pgn), None) if isinstance(pgn, str) and len(pgn) <= MAX_PGN_CHARS else None
    if raw is None or raw.problem:
        result.skipped[raw.problem if raw else "unreadable"] += 1
        return
    sides = [side for side in ("white", "black") if raw.headers.get(side.title(), "").lower() == name.lower()]
    if len(sides) != 1:
        result.skipped["unreadable"] += 1
        return
    if source == "chess.com":
        extra = {"url": game.get("url"), "speed": game.get("time_class")}
    else:
        named = game.get("speed")
        extra = {
            "speed": next((ours for ours, theirs in _LICHESS_SPEEDS.items() if named in theirs), None),
            "ended": _LICHESS_ENDINGS.get(str(game.get("status"))),
        }
    if not isinstance(extra.get("url"), str):
        extra["url"] = None
    _keep(result, _imported(raw, sides[0], source, **extra), known, seen)


def _checked(result: ImportResult, looked_at: int, name: str, site: str) -> ImportResult:
    """`result`, or a clear message when the player had nothing to bring in."""
    if looked_at == 0:
        raise ImportProblem(f"We found no games like that for {name} on {site}. Try other time controls.")
    return _newest_first(result)
