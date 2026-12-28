import { request, type MoveGrade } from '../../api'
import type { ReviewSnapshot, Side } from '../../board/game'
import type { GameReport } from '../../review/report'

export type Source = 'app' | 'chess.com' | 'lichess' | 'pgn'
export type Status = 'waiting' | 'done' | 'stopped' | 'failed'
export type Speed = 'bullet' | 'blitz' | 'rapid' | 'classical' | 'daily'
export type Site = 'chess.com' | 'lichess'

/** A game as listed (backend/app/background.py, GameLibrary). */
export interface GameSummary {
  id: string
  source: Source
  url: string | null
  played_at: string | null
  color: Side
  outcome: 'win' | 'loss' | 'draw' | null
  /** How it ended, as a sentence. */
  result: string | null
  opponent: string
  opponent_rating: number | null
  /** The name on the student's side in a game that was brought in, once that was kept: in a game from a PGN file it
   * may be somebody else. */
  player?: string | null
  speed: Speed | null
  /** How much help there was, in games played here. */
  mode: 'coached' | 'graded' | 'unassisted' | null
  opening: string | null
  /** It began from a position that was set up (the snapshot's `fen`). */
  set_position?: boolean
  /** How many, counting both sides'. */
  moves: number
  status: Status
  accuracy: number | null
}

export interface FullGame extends GameSummary {
  uci: string[]
  /** Null until it's been analysed, or without grades if it began from a set position (its `fen`). */
  snapshot: ReviewSnapshot | null
  report: GameReport | null
}

/** How the background analysis is going (Analyser.progress), and its settings. */
export interface Queue {
  /** "aside": it's leaving the computer to the engine you're using. */
  state: 'idle' | 'working' | 'paused' | 'aside'
  waiting: number
  finished: number
  /** Games that were taken off the queue, or didn't work. */
  stopped: number
  current: { id: string; opponent: string; move: number; of: number } | null
  seconds_left: number | null
  problem: string | null
  paused: boolean
  /** Whether mistakes in imported games become puzzles. */
  puzzles: boolean
  puzzle_limits: { game: number; untried: number }
  /** The usernames last used, by site. */
  accounts: Partial<Record<Site, string>>
}

export interface ImportOutcome {
  added: number
  duplicates: number
  text: string
  /** Games where we couldn't tell which side was the student's. */
  unclear: { white: string; black: string; played_at: string | null }[]
}

export const games = {
  list: () => request<GameSummary[]>('/games'),
  get: (id: string, signal?: AbortSignal) => request<FullGame>(`/games/${encodeURIComponent(id)}`, undefined, signal),
  /** Keep the grades a review worked out for the moves that were on the board when the game began. */
  keepGiven: (id: string, grades: MoveGrade[]) => request<{ kept: number }>(`/games/${encodeURIComponent(id)}/given`, { grades }),
  remove: (id: string) => request<{ removed: boolean }>(`/games/${encodeURIComponent(id)}`, undefined, undefined, 'DELETE'),
  importFrom: (site: Site, username: string, limit: number, speeds: Speed[]) =>
    request<ImportOutcome>('/games/import', { site, username, limit, speeds }),
  importPgn: (text: string, whose: { color?: Side; me?: string } = {}) =>
    request<ImportOutcome>('/games/import-pgn', { text, ...whose }),
  queue: () => request<Queue>('/analyse/queue'),
  changeQueue: (change: { paused?: boolean; puzzles?: boolean; first?: string; stop?: boolean; again?: boolean }) =>
    request<Queue>('/analyse/queue', change),
}

export const SPEEDS: { id: Speed; label: string }[] = [
  { id: 'rapid', label: 'Rapid' }, { id: 'blitz', label: 'Blitz' }, { id: 'bullet', label: 'Bullet' },
  { id: 'classical', label: 'Classical' }, { id: 'daily', label: 'Daily' },
]

export const SOURCES: Record<Source, string> = { app: 'Played here', 'chess.com': 'Chess.com', lichess: 'Lichess', pgn: 'PGN' }

/** "24 Oct 2026" */
export const day = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : 'No date'
