"""The background analysis of the student's games, what they say about their play, and "Why not this move?" on the
analysis board (/api/analyse/...)."""

from __future__ import annotations

import asyncio
import io
from collections import Counter, OrderedDict
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from typing import Literal

import chess
import chess.pgn
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..background import PUZZLES_PER_GAME, UNTRIED_PUZZLES, Analyser, LowPriorityStockfish
from ..config import Settings
from ..imports import MAX_PGN_CHARS, SPEEDS
from ..insights import by_phase, game_report, outcome_of, overview, top_weaknesses
from ..today import Weakness
from ..why_not import why_not
from .common import MovesIn, engine_service, legal_move, once, replay

@asynccontextmanager
async def lifespan(app):
    """Carry on with whatever was waiting when the server last stopped. It runs once every feature is set up, on the
    server's event loop (setup() doesn't, and the queue needs it)."""
    app.state.analyser.wake()
    yield


router = APIRouter(prefix="/api/analyse", lifespan=lifespan)


def setup(state, settings: Settings) -> None:
    state.analyser = Analyser(
        state.library,
        lambda: LowPriorityStockfish.start(settings.stockfish_path, hash_mb=min(64, settings.hash_mb)),
        puzzles=lambda: getattr(state, "puzzles", None),
        last_used=lambda: getattr(state.engines, "last_used", None),
    )
    state.why_nots = OrderedDict()  # answers, by position and move (common.once)
    state.why_nots_wanted = Counter()  # how many pages are waiting for each


async def shutdown(state) -> None:
    await state.analyser.close()


def signals(state) -> dict:
    """What the daily plan should know (fields of app.today.Signals)."""
    reports = state.library.reports()
    found = [Weakness.from_report(w) for w in top_weaknesses(reports)]
    # The part of the game that costs the most, so that the plan leans towards openings or endgames.
    area = {"opening": "openings", "endgame": "endgames"}.get(by_phase(reports)["weakest"])
    if area:
        found.append(Weakness(area=area))
    return {"weaknesses": tuple(found)}


def _analyser(request: Request) -> Analyser:
    return request.app.state.analyser


def _status(request: Request) -> dict:
    analyser = _analyser(request)
    return {
        **analyser.progress(), **{k: analyser.library.settings[k] for k in ("paused", "puzzles", "accounts")},
        "puzzle_limits": {"game": PUZZLES_PER_GAME, "untried": UNTRIED_PUZZLES},
    }


@router.get("/queue")
async def queue(request: Request) -> dict:
    """How the background analysis is going (Analyser.progress), its settings (paused, puzzles, accounts), and how
    many puzzles it makes at most: from one game, and waiting to be tried."""
    _analyser(request).wake()
    return _status(request)


class QueueIn(BaseModel):
    paused: bool | None = None  # the student's own switch
    puzzles: bool | None = None  # whether mistakes in imported games become puzzles
    first: str | None = Field(None, max_length=20)  # a game to do next
    stop: bool = False  # take everything off the queue
    again: bool = False  # and put it back


@router.post("/queue")
async def change_queue(body: QueueIn, request: Request) -> dict:
    """Change how the background analysis runs. Returns what GET does."""
    analyser = _analyser(request)
    library = analyser.library
    if body.puzzles is not None:
        library.set(puzzles=body.puzzles)
    if body.stop:
        analyser.cancel()
    if body.again:
        analyser.queue([*library.with_status("stopped"), *library.with_status("failed")])
    if body.first:
        if library.status(body.first) is None:
            raise HTTPException(404, "That game isn't here any more")
        analyser.first(body.first)
    if body.paused is not None:
        analyser.pause(body.paused)
    return _status(request)


@router.get("/overview")
async def what_games_say(
    request: Request,
    source: Literal["app", "chess.com", "lichess", "pgn"] | None = None,
    speed: Literal["bullet", "blitz", "rapid", "classical", "daily"] | None = None,
    since: date | None = None,
) -> dict:
    """insights.overview over every analysed game, or only those from one place, at one speed, or played since a day:
    weaknesses, results by colour and opening, phases and trend. `choices` is what there is to narrow it down to."""
    every = request.app.state.library.reports()
    wanted = [
        r for r in every
        if (source is None or r["source"] == source) and (speed is None or r["speed"] == speed)
        and (since is None or (r["played_at"] or "")[:10] >= since.isoformat())
    ]
    sources, speeds = {r["source"] for r in every}, {r["speed"] for r in every}
    return {
        **await asyncio.to_thread(overview, wanted),
        "all_games": len(every),
        "choices": {
            "sources": [s for s in ("app", "chess.com", "lichess", "pgn") if s in sources],
            "speeds": [s for s in SPEEDS if s in speeds],
        },
    }


class PgnIn(BaseModel):
    text: str = Field(max_length=MAX_PGN_CHARS)


@router.post("/pgn")
async def read_pgn(body: PgnIn) -> dict:
    """The first game in some pasted PGN, for the analysis board: {moves (UCI), fen (None from the normal start), tree,
    cut}. `tree` is the main line and the variations in one text, each variation in brackets after the move it's instead
    of ("e2e4,e7e5(c7c5,g1f3),g1f3"), as the page's own address has it. `cut` is how many variations stop early, at a
    move that can't be played. It copes with what the page's own reader doesn't: variations, comments and marks in any
    order, and several games at once."""
    return await asyncio.to_thread(_first_game, body.text)


class _Builder(chess.pgn.GameBuilder):
    """Tells a move that can't be played in the game itself from one in a variation, which is no reason to turn the
    game down."""

    def begin_game(self) -> None:
        super().begin_game()
        self.game.broken = False  # the main line stops at a move that can't be played
        self.game.cut = 0  # and this many variations do

    def handle_error(self, error: Exception) -> None:
        if len(self.variation_stack) == 1:
            self.game.broken = True
        elif not str(error).split(" in ")[0].endswith(("'*'", "'1-0'", "'0-1'", "'1/2-1/2'")):
            # Some programs write a result at the end of a variation. Nothing is lost there.
            self.game.cut += 1


def _first_game(text: str) -> dict:
    try:
        game = chess.pgn.read_game(io.StringIO(text.lstrip("\ufeff")), Visitor=_Builder)
        start = game.board() if game else None
    except ValueError:  # a position or a kind of chess it doesn't know
        raise HTTPException(400, "We couldn't read where that game starts from.") from None
    moves = list(game.mainline_moves()) if game else []
    if start is not None and (type(start) is not chess.Board or start.chess960):
        raise HTTPException(400, "That game isn't standard chess, so this board can't show it.")
    if game and game.broken:
        if not moves:
            raise HTTPException(400, "We couldn't read any moves in that. A game's moves look like 1. e4 e5 2. Nf3.")
        end = game.end().board()
        side = "White" if end.turn else "Black"
        raise HTTPException(400, f"{side}'s move {end.fullmove_number} in that game can't be played. Check it, or paste only the moves before it.")
    if not moves:
        raise HTTPException(400, "There are no moves in that. A game's moves look like 1. e4 e5 2. Nf3.")
    if not all(moves):  # "--" in a file: a turn nobody took
        raise HTTPException(400, "That game skips a turn, which this board can't show.")
    fen = start.fen()
    tree, skipped = _tree_text(game)
    return {
        "moves": [m.uci() for m in moves], "fen": None if fen == chess.STARTING_FEN else fen, "tree": tree,
        "cut": game.cut + skipped,
    }


def _tree_text(game: chess.pgn.Game) -> tuple[str, int]:
    """The game's moves with its variations in brackets, and how many variations stop at a skipped turn. The same move
    twice in one place (a file can have that) is one move, with what followed each. It keeps a list of what's left to
    write rather than calling itself, as lines can be nested as deep as a file likes."""
    skipped = 0
    written: list[str] = []
    todo: list[tuple[str, list[chess.pgn.GameNode]]] = [("after", [game])]  # each a move, however often it's there
    while todo:
        does, nodes = todo.pop()
        if does == "close":
            written.append(")")
            continue
        if does == "aside":
            written.append(f"({nodes[0].move.uci()}")
            todo += [("close", []), ("after", nodes)]
            continue
        following: dict[chess.Move, list[chess.pgn.GameNode]] = {}
        for child in (c for node in nodes for c in node.variations):
            if child.move:
                following.setdefault(child.move, []).append(child)
            else:
                skipped += 1
        if following:
            main, *others = following.values()
            written.append(f"{',' if written else ''}{main[0].move.uci()}")
            todo.append(("after", main))
            todo += [("aside", other) for other in reversed(others)]
    return "".join(written), skipped


class PlyIn(BaseModel, extra="allow"):
    uci: str  # plus san and grade


class SnapshotIn(BaseModel, extra="allow"):
    """The page's review of a game (ReviewSnapshot in frontend/src/board/game.ts)."""

    plies: list[PlyIn] = Field(max_length=2000)
    userColor: Literal["white", "black"]


class ReportIn(BaseModel):
    snapshot: SnapshotIn


@router.post("/report")
async def report(body: ReportIn, request: Request) -> dict:
    """insights.game_report for a review the page has, such as a game that's just finished."""
    snapshot = body.snapshot.model_dump()
    replay([p["uci"] for p in snapshot["plies"]], snapshot.get("fen"))
    try:
        return await asyncio.to_thread(game_report, {
            "color": snapshot["userColor"], "outcome": outcome_of(snapshot.get("result")), "snapshot": snapshot,
        })
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "That game's grades couldn't be read") from None


class WhyNotIn(MovesIn):
    move: str = Field(min_length=4, max_length=5)  # UCI: the one asked about, in the position after `moves`


@router.post("/why-not")
async def why_not_this_move(body: WhyNotIn, request: Request) -> dict:
    """Why not this move? Whether it's as good as the engine's, and why (why_not.Answer). It takes the engine a few
    seconds; asked again, it's the same answer and costs nothing. If the page moves on before it's here, it's given
    up, so that the engine is free for whatever comes next."""
    board = replay(body.moves, body.fen)
    if board.is_game_over():
        raise HTTPException(409, "The game is over in this position, so there's no move to ask about.")
    move, engines, state = legal_move(board, body.move), engine_service(request), request.app.state

    async def work() -> dict:
        return asdict(await why_not(board, move, engines))

    key = f"{body.fen or ''}|{','.join(body.moves)}|{move.uci()}"
    state.why_nots_wanted[key] += 1
    answer = asyncio.ensure_future(once(state.why_nots, key, work))
    # The request has been read, so the next thing to hear is that the page has gone (as in core._look_deeper).
    gone = asyncio.ensure_future(request.receive())
    try:
        await asyncio.wait({answer, gone}, return_when=asyncio.FIRST_COMPLETED)
        if not answer.done():
            raise HTTPException(499, "Nobody is waiting for this any more")
        return answer.result()
    finally:
        gone.cancel()
        answer.cancel()
        state.why_nots_wanted[key] -= 1
        if state.why_nots_wanted[key] <= 0:
            del state.why_nots_wanted[key]
            # `once` keeps the work going for whoever asks next. Here nobody is: finished, it's left alone by this.
            if (task := state.why_nots.get(key)) is not None and not task.done():
                task.cancel()
                del state.why_nots[key]
