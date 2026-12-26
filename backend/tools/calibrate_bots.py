"""Find out how strong the bots (app/bots.py) really are, and whether they go wrong in believable ways.

They play each other and Stockfish limited to a set rating (its UCI_Elo option, from 1320 up). From the results
come ratings that explain them best (the Elo model), with Stockfish's own as the fixed points. Below 1320 there's
nothing fixed to compare with, so those ratings rest on the bots' results against each other.

Every finished game is added to a results file straight away, so a run can be stopped, and later runs add to it.
Results are kept per skill: change a bot's skill and it starts again as a new player.

    python -m tools.calibrate_bots play --minutes 8                 # every bot against its neighbours
    python -m tools.calibrate_bots play --minutes 8 --ladder        # plain skills, to choose the bots' from
    python -m tools.calibrate_bots table                            # what the results so far say
    python -m tools.calibrate_bots sanity --positions 300           # pieces hung and won, mates played, openings
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import replace
from pathlib import Path

import chess
import chess.engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import bots  # noqa: E402
from app.config import Settings  # noqa: E402
from app.engine import EngineService  # noqa: E402
from app.levels import Level  # noqa: E402

RESULTS = Path(tempfile.gettempdir()) / "chess-coach-calibration.jsonl"
# Bump when the way bots choose their moves changes, so old results don't count for the new way.
MODEL = 3

# Stockfish's settings to measure against. It picks its (weakened) move at a depth of about 1-6 whatever the time
# allowed, so a fixed small depth gives its full strength at that setting, and quickly.
ANCHORS = (1320, 1500, 1700, 1900, 2100, 2300)
ANCHOR_DEPTH = 9
LADDER = (-600, -400, -200, 0, 200, 400, 600, 800, 1000, 1200, 1400, 1600, 1800, 2000)
MAX_PLIES = 220  # then the engine decides: a big advantage is a win, anything else a draw
CLEAR_ADVANTAGE = 5.0

# ----------------------------------------------------------------------------------------- playing

_engines: EngineService | None = None
_loop: asyncio.AbstractEventLoop | None = None


def _start_worker() -> None:
    global _engines, _loop
    os.nice(10)  # the app, and everything else, comes first
    _loop = asyncio.new_event_loop()
    _engines = EngineService(Settings.from_env())
    _loop.run_until_complete(_engines.start_player(threads=1, hash_mb=16))


def _player(name: str) -> bots.Bot | Level:
    """"wren@650" is a bot at a skill, "skill@650" a plain player of that skill, "stockfish@1500" Stockfish."""
    kind, _, number = name.split("#")[0].partition("@")
    if kind == "stockfish":
        return Level(name, name, int(number), "", {"UCI_LimitStrength": True, "UCI_Elo": int(number)},
                     chess.engine.Limit(depth=ANCHOR_DEPTH))
    if kind == "skill":
        orrin = bots.BOTS_BY_ID["orrin"]
        return replace(orrin, id=name, skill=int(number), style=bots.STYLES["classical"])
    return replace(bots.BOTS_BY_ID[kind], skill=int(number))


async def _game(white: str, black: str, seed: int) -> dict:
    rng = random.Random(seed)
    sides = {chess.WHITE: _player(white), chess.BLACK: _player(black)}
    board = chess.Board()
    started = time.monotonic()
    slowest = 0.0
    while True:
        outcome = board.outcome()
        if outcome or board.is_repetition(3) or board.halfmove_clock >= 100:
            score = 0.5 if outcome is None or outcome.winner is None else float(outcome.winner)
            ending = outcome.termination.name.lower() if outcome else "repetition or 50 moves"
            break
        if board.ply() >= MAX_PLIES:
            best = (await _engines.look(board, 10, [next(iter(board.legal_moves))]))[0]
            pawns = bots._pawns(chess.engine.PovScore(best.score, board.turn).white())
            score = 1.0 if pawns > CLEAR_ADVANTAGE else 0.0 if pawns < -CLEAR_ADVANTAGE else 0.5
            ending = "too long"
            break
        player = sides[board.turn]
        at = time.monotonic()
        if isinstance(player, Level):
            move = await _engines.play(board, player)
        else:
            move = await bots.choose_move(_engines, board, player, rng)
            slowest = max(slowest, time.monotonic() - at)
        board.push(move)
    return {
        "white": white, "black": black, "score": score, "plies": board.ply(), "ending": ending,
        "seconds": round(time.monotonic() - started, 1), "slowest": round(slowest, 2),
        "moves": " ".join(m.uci() for m in board.move_stack),
    }


def _play(white: str, black: str, seed: int) -> dict:
    return _loop.run_until_complete(_game(white, black, seed))


def _name(bot: bots.Bot) -> str:
    return f"{bot.id}@{bot.skill}#{MODEL}"


def _pairings(ladder: bool, only: list[str], low: int, high: int) -> list[tuple[str, str]]:
    """Who plays whom: each against the few nearest above it, and those in Stockfish's range against it."""
    if ladder:
        skills = [s for s in LADDER if low <= s <= high]
        names, ratings = [f"skill@{s}#{MODEL}" for s in skills], [s + 200 for s in skills]
    else:
        people = [bot for bot in bots.BOTS if not bot.level]
        names, ratings = [_name(bot) for bot in people], [bot.rating for bot in people]
    pairs = []
    for i, name in enumerate(names):
        pairs += [(name, other) for other in names[i + 1:i + (3 if ladder else 4)]]
        pairs += [(name, f"stockfish@{a}") for a in ANCHORS if abs(a - ratings[i]) <= 350]
    if only:
        pairs = [p for p in pairs if any(n.split("@")[0] in only or n.split("#")[0] in only for n in p)]
    return pairs


def play(args: argparse.Namespace) -> None:
    pairs = _pairings(args.ladder, args.only, args.low, args.high)
    done = Counter(frozenset((g["white"], g["black"])) for g in _read(args.results))
    stop = time.monotonic() + args.minutes * 60
    played = 0
    with ProcessPoolExecutor(args.workers, initializer=_start_worker) as pool, args.results.open("a") as out:
        running = set()
        while time.monotonic() < stop:
            while len(running) < args.workers:
                pair = min(pairs, key=lambda p: (done[frozenset(p)], random.random()))
                if done[frozenset(pair)] >= args.games:
                    break
                n = done[frozenset(pair)]
                done[frozenset(pair)] += 1
                white, black = pair if n % 2 else reversed(pair)
                running.add(pool.submit(_play, white, black, random.randrange(2**32)))
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                out.write(json.dumps(future.result()) + "\n")
                out.flush()
                played += 1
        for future in running:
            out.write(json.dumps(future.result()) + "\n")
            played += 1
    print(f"{played} games added to {args.results}")


# ----------------------------------------------------------------------------------------- ratings


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def fit(games: list[dict]) -> dict[str, float]:
    """The ratings that make these results most likely, with Stockfish's settings held at their own."""
    scores: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])  # pair -> [games, white's score]
    for g in games:
        entry = scores[g["white"], g["black"]]
        entry[0] += 1
        entry[1] += g["score"]
    names = {n for pair in scores for n in pair}
    fixed = {n: float(n.split("@")[1]) for n in names if n.startswith("stockfish")}
    ratings = {n: fixed.get(n, 1000.0) for n in names}
    # Half a drawn game against a 1000-rated player keeps a player with only wins or losses finite.
    for _ in range(400):
        biggest = 0.0
        for name in names - fixed.keys():
            slope, curve = 0.5 * (0.5 - bots.expected_score(ratings[name], 1000)), 0.02
            for (white, black), (n, score) in scores.items():
                if name not in (white, black):
                    continue
                other = black if name == white else white
                expected = bots.expected_score(ratings[name], ratings[other])
                slope += (score if name == white else n - score) - n * expected
                curve += n * expected * (1 - expected)
            step = max(-200.0, min(200.0, slope / curve / (math.log(10) / 400)))
            ratings[name] += step
            biggest = max(biggest, abs(step))
        if biggest < 0.5:
            break
    return ratings


def _show(name: str) -> str:
    return name.split("#")[0]


def table(args: argparse.Namespace) -> None:
    current = {_name(bot) for bot in bots.BOTS}
    games = [
        g for g in _read(args.results)
        if all(n.startswith("stockfish") or (n.startswith("skill") and n.endswith(f"#{MODEL}") if args.ladder
                                             else n in current) for n in (g["white"], g["black"]))
    ]
    if not games:
        sys.exit("No games yet for these players: run `play` first.")
    ratings = fit(games)
    rng = random.Random(1)
    spread = defaultdict(list)
    for _ in range(60):
        for name, rating in fit(rng.choices(games, k=len(games))).items():
            spread[name].append(rating)
    shown = {_name(bot): bot.rating for bot in bots.BOTS}
    count = Counter(n for g in games for n in (g["white"], g["black"]))
    print(f"{len(games)} games\n\n{'player':<18}{'shown':>6}{'found':>7}{'give or take':>14}{'games':>7}{'plies':>7}")
    order = sorted(ratings, key=lambda n: (not n.startswith("stockfish"), ratings[n]))
    for name in order:
        if name.startswith("stockfish"):
            continue
        mean = sum(spread[name]) / len(spread[name])
        error = 2 * math.sqrt(sum((r - mean) ** 2 for r in spread[name]) / len(spread[name]))
        plies = [g["plies"] for g in games if name in (g["white"], g["black"])]
        print(f"{_show(name):<18}{shown.get(name, ''):>6}{ratings[name]:>7.0f}{error:>14.0f}{count[name]:>7}"
              f"{sum(plies) / len(plies):>7.0f}")
    print(f"\n{'match':<40}{'score':>12}{'':>6}{'expected':>9}")
    results = defaultdict(lambda: [0, 0.0])
    for g in games:
        first, second = sorted((g["white"], g["black"]), key=lambda n: ratings[n])
        results[first, second][0] += 1
        results[first, second][1] += g["score"] if g["white"] == second else 1 - g["score"]
    for (low, high), (n, score) in sorted(results.items(), key=lambda r: (ratings[r[0][0]], ratings[r[0][1]])):
        print(f"{_show(high) + ' v ' + _show(low):<40}{score:>6.1f} /{n:>4}{score / n:>6.0%}"
              f"{bots.expected_score(ratings[high], ratings[low]):>9.0%}")
    print("\nHow they ended:", dict(Counter(g["ending"] for g in games).most_common()))
    print("Slowest bot move:", max(g["slowest"] for g in games), "s")


# ------------------------------------------------------------------------------------------ sanity


def _moments(games: list[dict], wanted: int, rng: random.Random) -> tuple[list[list[str]], list[list[str]]]:
    """Positions (as the moves leading to them) with a checkmate in one to play, and with a piece worth 5 or more that
    might simply be taken. The same ones for every bot, so they can be compared."""
    mates: list[list[str]] = []
    loose: list[list[str]] = []
    for game in rng.sample(games, len(games)):
        if len(mates) >= wanted and len(loose) >= wanted:
            break
        moves = game["moves"].split()
        board = chess.Board()
        found_mate = found_loose = False  # one of each per game, so that one game doesn't count many times
        for ply, uci in enumerate(moves):
            if ply >= 8 and not found_mate and any(_mates(board, m) for m in board.legal_moves):
                found_mate = True
                if len(mates) < wanted:
                    mates.append(moves[:ply])
            elif ply >= 8 and not found_loose and _loose(board):
                found_loose = True
                if len(loose) < 3 * wanted:
                    loose.append(moves[:ply])
            board.push_uci(uci)
    return mates, loose


def _loose(board: chess.Board) -> set[chess.Square]:
    """Where the side to move can win a rook or a queen."""
    return {
        square for piece in (chess.ROOK, chess.QUEEN) for square in board.pieces(piece, not board.turn)
        if bots._exchange(board, square, board.turn) >= 5
    }


def _after(moves: list[str]) -> chess.Board:
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    return board


async def _count(bot: bots.Bot, games: list[dict], mates: list[list[str]], loose: list[list[str]], positions: int,
                 wanted: int) -> Counter:
    """How often `bot` mates in one and takes a big piece that's free, and how its moves go in positions from `games`."""
    rng = random.Random(7)
    counts: Counter = Counter()
    for moves in mates:
        board = _after(moves)
        counts["mates"] += 1
        counts["mated"] += _mates(board, await bots.choose_move(_engines, board, bot, rng))
    for moves in loose:
        if counts["free"] >= wanted:
            break
        board = _after(moves)
        squares = _loose(board)
        worth = {line.move: bots._pawns(line.score) for line in await _engines.look(board, 7, time=1.0)}
        taking = [v for m, v in worth.items() if m.to_square in squares]
        others = [v for m, v in worth.items() if m.to_square not in squares]
        # It has to be clearly the thing to do.
        if not taking or not others or max(taking) - max(others) < 3:
            continue
        counts["free"] += 1
        counts["took"] += (await bots.choose_move(_engines, board, bot, rng)).to_square in squares
    while counts["moves"] < positions:
        moves = rng.choice(games)["moves"].split()
        board = _after(moves[: rng.randrange(8, max(9, len(moves)))])
        if board.is_game_over():
            continue
        worth = {line.move: bots._pawns(line.score) for line in await _engines.look(board, 7, time=1.0)}
        best = max(worth.values())
        if abs(best) >= 8:
            continue  # decided already
        side = board.turn
        move = await bots.choose_move(_engines, board, bot, rng)
        after = board.copy(stack=False)
        after.push(move)
        # Hung: the opponent can now simply win a piece, and a better move would have kept it.
        loss = max((bots._exchange(after, s, not side) for s in chess.SquareSet(after.occupied_co[side])), default=0)
        drop = best - worth.get(move, best)
        counts["moves"] += 1
        counts["hung"] += loss >= 2 and drop >= 2
        counts["blunders"] += drop >= 2
        counts["best"] += drop < 0.3
        counts["lost centipawns"] += round(100 * min(10.0, drop))
    return counts


def _mates(board: chess.Board, move: chess.Move) -> bool:
    if not board.gives_check(move):
        return False
    board.push(move)
    mate = board.is_checkmate()
    board.pop()
    return mate


def _sanity(*args) -> Counter:
    return _loop.run_until_complete(_count(*args))


def sanity(args: argparse.Namespace) -> None:
    """How each bot goes wrong, in positions from games by players like it."""
    games = _read(args.results)
    people = [bot for bot in bots.BOTS if not bot.level and (not args.only or bot.id in args.only)]
    if not games:
        sys.exit("No games to take positions from: run `play` first.")

    def like(bot: bots.Bot) -> list[dict]:
        def near(name: str) -> bool:
            kind, _, skill = _show(name).partition("@")
            return kind != "stockfish" and abs(int(skill) - bot.skill) <= 300
        return [g for g in games if near(g["white"]) or near(g["black"])] or games

    wanted = max(20, args.positions // 4)
    mates, loose = _moments(games, wanted, random.Random(7))
    with ProcessPoolExecutor(args.workers, initializer=_start_worker) as pool:
        counted = [(bot, pool.submit(_sanity, bot, like(bot), mates, loose, args.positions, wanted)) for bot in people]
        print(f"{'bot':<10}{'mates in one':>14}{'takes a free rook or queen':>28}{'hangs a piece':>15}{'blunders':>10}"
              f"{'good moves':>12}{'lost/move':>11}")
        for bot, future in counted:
            c = future.result()
            n = c["moves"]
            print(f"{bot.name:<10}{c['mated'] / max(1, c['mates']):>8.0%} of {c['mates']:<3}"
                  f"{c['took'] / max(1, c['free']):>21.0%} of {c['free']:<3}{c['hung'] / n:>14.0%}{c['blunders'] / n:>10.0%}"
                  f"{c['best'] / n:>12.0%}{c['lost centipawns'] / n / 100:>11.2f}")
    asyncio.run(_check_openings())


async def _check_openings() -> None:
    """No opening line should leave the bot that plays it more than a pawn or so down."""
    engines = EngineService(Settings.from_env())
    await engines.start_player(threads=1)
    for key, (name, _) in bots.OPENINGS.items():
        board = chess.Board()
        for uci in bots._opening_moves(key):
            board.push_uci(uci)
        best = (await engines.look(board, 12, time=1.0))[0]
        white = bots._pawns(chess.engine.PovScore(best.score, board.turn).white())
        if any(key in bot.white for bot in bots.BOTS) and white < -1 or any(key in bot.black for bot in bots.BOTS) and white > 1:
            print(f"Opening {key} ({name}): {white:+.1f} for White after {bots.OPENINGS[key][1]}")
    await engines._player.quit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", choices=("play", "table", "sanity"))
    parser.add_argument("--results", type=Path, default=RESULTS, help=f"where the games are kept ({RESULTS})")
    parser.add_argument("--minutes", type=float, default=8)
    parser.add_argument("--games", type=int, default=1000, help="stop at this many per pairing")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2 - 1))
    parser.add_argument("--ladder", action="store_true", help="plain players of set skills instead of the bots")
    parser.add_argument("--low", type=int, default=min(LADDER), help="the lowest skill on the ladder to play")
    parser.add_argument("--high", type=int, default=max(LADDER), help="and the highest")
    parser.add_argument("--only", nargs="*", default=[], help="only these bots")
    parser.add_argument("--positions", type=int, default=300, help="for sanity, per bot")
    args = parser.parse_args()
    {"play": play, "table": table, "sanity": sanity}[args.job](args)


if __name__ == "__main__":
    main()
