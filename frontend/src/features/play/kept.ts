import { timeLeft } from '../../board/clock'
import { buildGame } from '../../board/game'
import type { GameState } from './useCoachGame'

// The game in Play, kept in this browser so a reload (or closing the page) doesn't lose it.

const KEY = 'chess-coach.game'
const VERSION = 1
/** A finished game is still there after a reload, with its result, but not the next day. */
const FINISHED_FOR = 30 * 60_000

const FIELDS = [
  'id', 'userColor', 'level', 'plies', 'evals', 'phase', 'messages', 'pendingRetry', 'retryingPly', 'hints', 'failed',
  'assistance', 'resigned', 'clock', 'timedOut', 'outcome', 'recorded', 'setPlies', 'startedFrom', 'practising',
  'timing', 'clocks', 'drawAgainAt', 'fen', 'threatCheck', 'threatLog', 'standingThreat',
  'faced', 'facedMoves', // an older version's games don't have these
] as const satisfies readonly (keyof GameState)[]
type Kept = Pick<GameState, (typeof FIELDS)[number]>

interface Stored {
  version: number
  /** When it was stored (ms), so a clock that was running then can be charged up to that moment. */
  at: number
  /** How long the student had spent on it (ms). */
  spent: number
  game: Kept
}

export function keepGame(state: GameState, spent: number) {
  try {
    if (state.phase === 'setup') return
    const game = Object.fromEntries(FIELDS.map((f) => [f, state[f]])) as unknown as Kept
    localStorage.setItem(KEY, JSON.stringify({ version: VERSION, at: Date.now(), spent, game } satisfies Stored))
  } catch {
    // storage is full or unavailable: the game just won't survive a reload
  }
}

/** `changed` is called when another tab has kept its game, which is then the one to go on with. */
export function whenKeptElsewhere(changed: () => void) {
  const stored = (e: StorageEvent) => {
    if (e.key === KEY && e.newValue) changed()
  }
  window.addEventListener('storage', stored)
  return () => window.removeEventListener('storage', stored)
}

/** The game that was being played when the page was last open, if there was one. */
export function keptGame(): { game: Kept; spent: number } | null {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Stored | null
    if (stored?.version !== VERSION) return null
    const { game, at, spent } = stored
    if (game.phase === 'over' && Date.now() - at > FINISHED_FOR) return null
    buildGame(game.plies, game.fen) // throws if the moves don't make a game
    const clock = game.clock
    return {
      spent,
      game: {
        ...game,
        fen: game.fen ?? null, // a game kept by an older version began at the start
        // Nor did it ask about threats.
        threatCheck: game.threatCheck ?? null,
        threatLog: game.threatLog ?? [],
        standingThreat: game.standingThreat ?? null,
        // Or follow the student's own opponents.
        faced: game.faced ?? false,
        facedMoves: game.facedMoves ?? [],
        // A game kept while the board waited for an answer about a threat: it doesn't wait any more.
        phase: (game.phase as string) === 'threat' ? 'user' : game.phase,
        // What was still being fetched is gone; a result that was on its way is sent again (it only counts once).
        messages: game.messages.filter((m) => !m.loading),
        recorded: typeof game.recorded === 'string' ? null : game.recorded,
        clock: clock?.running
          ? { ...clock, [clock.running]: timeLeft(clock, clock.running, at), running: null, since: null }
          : clock,
      },
    }
  } catch {
    return null
  }
}
