"""Stockfish processes: one analyses at full strength, the other plays as the opponent."""

from __future__ import annotations

import asyncio
import logging
import time as clock
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

import chess
import chess.engine

from .config import Settings
from .levels import Level

log = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass(frozen=True)
class Line:
    """One candidate move with the engine's evaluation and main line."""

    score: chess.engine.Score  # from the point of view of the side to move
    pv: tuple[chess.Move, ...]  # starts with the candidate move itself

    @property
    def move(self) -> chess.Move:
        return self.pv[0]


@dataclass(frozen=True)
class Analysis:
    """The engine's verdict on a position. `lines` is best-first and empty when the game is over."""

    turn: chess.Color
    score: chess.engine.Score  # side to move's point of view, assuming best play
    lines: tuple[Line, ...]
    depth: int | None = None  # how many half-moves ahead the engine got, where it said

    @property
    def best(self) -> Line | None:
        return self.lines[0] if self.lines else None

    def line_for(self, move: chess.Move) -> Line | None:
        return next((line for line in self.lines if line.move == move), None)

    def white_score(self) -> chess.engine.Score:
        return chess.engine.PovScore(self.score, self.turn).white()


# "Look deeper" on the analysis board: as far as it gets in this many seconds, and never less than the usual look.
DEEP_DEPTH = 30
DEEP_TIME = 8.0
# Threats only need a quick look; they're context for the explanation, not part of the grade.
THREAT_DEPTH = 14
# The longest a bot looks at its candidate moves, in seconds (EngineService.look).
LOOK_TIME = 0.4
# Comparing moves to explain a solution (EngineService.weigh): deep enough for a tactic, and never long.
WEIGH_DEPTH = 14
WEIGH_TIME = 1.0


def _position_key(board: chess.Board) -> str:
    # The move history matters, not just the FEN: it decides repetition draws.
    return board.root().fen() + "|" + " ".join(move.uci() for move in board.move_stack)


class EngineService:
    CACHE_SIZE = 2048

    def __init__(self, settings: Settings):
        self.settings = settings
        self._analyser: chess.engine.UciProtocol | None = None
        self._player: chess.engine.UciProtocol | None = None
        # The opponent needs little memory. On a small server ($COACH_ENGINE_HASH_MB turned down) it takes less.
        self._player_config = {"Threads": 2, "Hash": min(64, settings.hash_mb)}
        self._stopping = False
        self._analyse_lock = asyncio.Lock()
        self._play_lock = asyncio.Lock()
        self._cache: OrderedDict[str, Analysis] = OrderedDict()
        # When someone last asked for something (time.monotonic()), so work in the background can keep out of the way.
        self.last_used = clock.monotonic()

    @property
    def name(self) -> str:
        return self._analyser.id.get("name", "Stockfish") if self._analyser else "not started"

    async def start(self) -> None:
        await self._start_analyser()
        await self.start_player()

    async def _start_analyser(self) -> None:
        _, self._analyser = await chess.engine.popen_uci(self.settings.stockfish_path)
        await self._analyser.configure(
            {"Threads": self.settings.analysis_threads, "Hash": self.settings.hash_mb}
        )

    async def start_player(self, threads: int | None = None, hash_mb: int | None = None) -> None:
        """Start only the opponent's process: all that look() and play() need (tools/calibrate_bots.py)."""
        if threads is not None:
            self._player_config["Threads"] = threads
        if hash_mb is not None:
            self._player_config["Hash"] = hash_mb
        _, self._player = await chess.engine.popen_uci(self.settings.stockfish_path)
        await self._player.configure(self._player_config)

    async def _ask_analyser(self, request: Callable[[chess.engine.UciProtocol], Awaitable[T]]) -> T:
        return await self._ask(lambda: self._analyser, self._start_analyser, request)

    async def _ask_player(self, request: Callable[[chess.engine.UciProtocol], Awaitable[T]]) -> T:
        return await self._ask(lambda: self._player, self.start_player, request)

    async def _ask(
        self,
        engine: Callable[[], chess.engine.UciProtocol],
        restart: Callable[[], Awaitable[None]],
        request: Callable[[chess.engine.UciProtocol], Awaitable[T]],
    ) -> T:
        """What one of the processes answers. If its Stockfish has died, it's started again and asked once more, so
        a crash costs a moment rather than the rest of the session. Called with that process's lock held."""
        try:
            return await request(engine())
        except (chess.engine.EngineTerminatedError, ConnectionError) as problem:
            if self._stopping:
                raise
            log.warning("Stockfish stopped (%s). Starting it again.", problem)
            await restart()
            return await request(engine())

    async def stop(self) -> None:
        self._stopping = True
        for engine in (self._analyser, self._player):
            if engine is not None:
                try:
                    await engine.quit()
                except chess.engine.EngineTerminatedError:
                    pass

    async def analyse(self, board: chess.Board, deep: bool = False) -> Analysis:
        """The engine's look at a position. `deep` takes longer over it, and is kept apart from the usual look, which
        is what moves are graded with."""
        self.last_used = clock.monotonic()
        key = ("deep|" if deep else "") + _position_key(board)
        async with self._analyse_lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached
            analysis = await self._run_analysis(board, deep)
            self.last_used = clock.monotonic()
            self._remember(key, analysis)
            return analysis

    def _remember(self, key: str, analysis: Analysis) -> None:
        self._cache[key] = analysis
        if len(self._cache) > self.CACHE_SIZE:
            self._cache.popitem(last=False)

    async def _run_analysis(self, board: chess.Board, deep: bool = False) -> Analysis:
        if board.is_checkmate():
            return Analysis(board.turn, chess.engine.Mate(0), ())
        if board.is_game_over():  # stalemate, insufficient material, 75-move rule, fivefold repetition
            return Analysis(board.turn, chess.engine.Cp(0), ())

        limit = chess.engine.Limit(
            depth=max(DEEP_DEPTH, self.settings.analysis_depth) if deep else self.settings.analysis_depth,
            time=max(DEEP_TIME, self.settings.analysis_time) if deep else self.settings.analysis_time,
        )
        infos = await self._ask_analyser(lambda e: e.analyse(board, limit, multipv=self.settings.analysis_lines))
        lines = tuple(
            Line(info["score"].pov(board.turn), tuple(info["pv"]))
            for info in infos
            if info.get("pv") and "score" in info
        )
        if not lines:
            raise RuntimeError(f"Engine returned no analysis for {board.fen()}")
        return Analysis(board.turn, lines[0].score, lines, infos[0].get("depth"))

    async def threat(self, board: chess.Board) -> Line | None:
        """What the side that just moved would play if it could move again (a null-move search).

        None when the side to move is in check (passing would be illegal) or the game is over.
        """
        if board.is_check() or board.is_game_over():
            return None
        self.last_used = clock.monotonic()
        key = "threat|" + _position_key(board)
        async with self._analyse_lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key].best
            passed = board.copy(stack=False)
            passed.push(chess.Move.null())
            # Engines don't accept null moves in a move list, so search the resulting FEN instead.
            probe = chess.Board(passed.fen())
            limit = chess.engine.Limit(depth=THREAT_DEPTH, time=self.settings.analysis_time)
            info = await self._ask_analyser(lambda e: e.analyse(probe, limit))
            pv = tuple(info.get("pv") or ())
            lines = (Line(info["score"].pov(probe.turn), pv),) if pv and "score" in info else ()
            self._remember(key, Analysis(probe.turn, lines[0].score if lines else chess.engine.Cp(0), lines))
            return lines[0] if lines else None

    async def look(
        self,
        board: chess.Board,
        depth: int,
        moves: Sequence[chess.Move] | None = None,
        time: float = LOOK_TIME,
    ) -> tuple[Line, ...]:
        """A quick look at many moves at once, best first: every legal move, or just `moves`.

        For the bots (bots.choose_move). It runs on the opponent's process with one thread, so it never keeps
        the coach's analysis waiting, and nothing is cached. `time` (seconds) caps it on a slow or busy machine.
        """
        wanted = list(board.legal_moves) if moves is None else list(moves)
        if not wanted:
            return ()
        self.last_used = clock.monotonic()
        async with self._play_lock:
            infos = await self._ask_player(
                lambda e: e.analyse(
                    board,
                    chess.engine.Limit(depth=depth, time=time),
                    multipv=len(wanted),
                    root_moves=wanted,
                    options={"Threads": 1},
                )
            )
        return tuple(
            Line(info["score"].pov(board.turn), tuple(info["pv"]))
            for info in infos
            if info.get("pv") and "score" in info
        )

    async def weigh(
        self,
        board: chess.Board,
        moves: Sequence[chess.Move] | None = None,
        depth: int = WEIGH_DEPTH,
        time: float = WEIGH_TIME,
    ) -> tuple[Line, ...]:
        """How good each of `moves` is (every legal move, if none are given), best first, each with the line that
        follows it.

        Like look(), but on the analysing process, so the opponent's process stays free to answer the student, and
        what it finds is kept. For explaining why a puzzle's solution works (solution.py).
        """
        wanted = list(board.legal_moves) if moves is None else list(dict.fromkeys(moves))
        if not wanted:
            return ()
        self.last_used = clock.monotonic()
        key = f"weigh|{depth}|{' '.join(sorted(m.uci() for m in wanted))}|{_position_key(board)}"
        async with self._analyse_lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key].lines
            infos = await self._ask_analyser(
                lambda e: e.analyse(board, chess.engine.Limit(depth=depth, time=time), multipv=len(wanted), root_moves=wanted)
            )
            self.last_used = clock.monotonic()
            lines = tuple(
                Line(info["score"].pov(board.turn), tuple(info["pv"]))
                for info in infos
                if info.get("pv") and "score" in info
            )
            self._remember(key, Analysis(board.turn, lines[0].score if lines else chess.engine.Cp(0), lines))
            return lines

    async def play(self, board: chess.Board, level: Level) -> chess.Move:
        self.last_used = clock.monotonic()
        async with self._play_lock:
            result = await self._ask_player(lambda e: e.play(board, level.limit, options=level.options))
        if result.move is None:
            raise RuntimeError(f"Engine returned no move for {board.fen()}")
        return result.move
