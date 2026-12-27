import { request, type Analysis } from '../../api'
import type { PhaseName } from '../../review/report'

/** Something that keeps going wrong (backend/app/insights.py, weaknesses). */
export interface Weakness {
  id: string
  title: string
  /** How often: "4 times, in 3 of your last 12 games." */
  text: string
  advice: string
  /** The page to practise it on. */
  practice: string
  /** False while there are too few games to be sure. */
  certain: boolean
  example: Example
  /** Every one of them, the newest first. */
  examples: Example[]
}

export interface Example {
  game: string
  ply: number
  move: string
  opponent: string
  played_at: string | null
  text: string
}

export interface Results {
  games: number
  wins: number
  draws: number
  losses: number
  /** Points out of 100: a win is a whole one, a draw is half. */
  score: number | null
  accuracy: number | null
  certain: boolean
}

export interface Overview {
  /** How many games the weaknesses come from. */
  games: number
  enough: boolean
  note: string | null
  /** Mistakes with nothing on the board to blame them on. */
  quiet: number
  weaknesses: Weakness[]
  results: { white: Results; black: Results }
  openings: (Results & { name: string; color: 'white' | 'black'; opening_accuracy: number | null })[]
  phases: { phases: Record<PhaseName, { accuracy: number | null; games: number }>; weakest: PhaseName | null; text: string }
  trend: { text: string }
  /** Games played with hints and take-backs: in the weaknesses, but not in the results or the averages. */
  coached: number
  /** How many games began from a position that was set up: they're left out of the results too. */
  set_positions?: number
  /** How many games there are before any filter, and what they can be narrowed down to. */
  all_games: number
  choices: { sources: string[]; speeds: string[] }
}

/** Only some of the games: from one place, at one speed, or played since a day ("2026-10-24"). */
export interface OverviewFilter {
  source?: string
  speed?: string
  since?: string
}

export function fetchOverview(only: OverviewFilter = {}, signal?: AbortSignal) {
  const query = new URLSearchParams(Object.entries(only).filter(([, value]) => value))
  return request<Overview>(`/analyse/overview${query.size ? `?${query}` : ''}`, undefined, signal)
}

/** The first game in some pasted PGN. */
export interface ReadPgn {
  /** Its main line (UCI). */
  moves: string[]
  /** Where it starts from, if that isn't the usual place. */
  fen: string | null
  /** Its main line and its variations, in one text (tree.ts, readMoves). */
  tree: string
  /** How many variations stop early, at a move that can't be played. */
  cut: number
}
export const readPgn = (text: string) => request<ReadPgn>('/analyse/pgn', { text })

/** A longer look at a position than api.analyze takes. */
export const lookDeeper = (moves: string[], fen?: string, signal?: AbortSignal) =>
  request<Analysis>('/analyze', { moves, fen, deep: true }, signal)

/** What the side that has just moved is threatening, or null if it isn't threatening anything. */
export interface Threat {
  uci: string
  san: string
}
export const fetchThreat = (moves: string[], fen?: string, signal?: AbortSignal) =>
  request<Threat | null>('/threat', { moves, fen }, signal)

/** Why not this move? (backend/app/why_not.py) */
export interface WhyNot {
  /** "only": the only legal move. "still": worse, but it still wins. "lost": worse, but the game was lost already. */
  verdict: 'only' | 'best' | 'equal' | 'little' | 'clear' | 'still' | 'lost'
  /** "17.Qh5 is clearly worse" */
  title: string
  points: WhyNotPoint[]
  /** The move, the engine's best answer to it, and what follows. */
  line: LineMove[]
  /** What the engine would play, with its line. Empty if that's the move asked about. */
  better: LineMove[]
}
export interface LineMove {
  uci: string
  /** "17...Nxh5" */
  san: string
}
/** Part of the answer, and the position it's about: `at` moves along one of the two lines. */
export interface WhyNotPoint {
  text: string
  line: 'asked' | 'better'
  at: number
  squares: string[]
  /** What's threatened there, as moves to draw. */
  arrows: [string, string][]
}
/** The answer about `move` (UCI) in the position after `moves`. It takes the engine a few seconds the first time. */
export const fetchWhyNot = (moves: string[], move: string, fen?: string, signal?: AbortSignal) =>
  request<WhyNot>('/analyse/why-not', { moves, fen, move }, signal)
