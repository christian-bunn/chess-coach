import { request, type Analysis } from '../../api'
import type { Side } from '../../board/game'

// Types mirror backend/app/routes/spot.py.

/** For a card: how the drill has gone so far. */
export interface Summary {
  /** Finished rounds. */
  rounds: number
  last: Tally | null
  /** Positions answered in a round that's still going. Null when there isn't one. */
  answered: number | null
  /** Positions in a round. */
  of: number
}

export interface Tally {
  right: number
  of: number
  /** How many held a tactic; in how many of those the student said so; and in how many they found the move too. */
  tactics: number
  spotted: number
  found: number
  /** Quiet positions they said held one. */
  false_alarms: number
}

/** A position that's been answered. */
export interface Result {
  number: number
  /** Whether there was one. */
  tactic: boolean
  /** What the student said. */
  said: boolean
  right: boolean
  fen: string
  side: Side
  title: string
  text: string[]
  /** Their move and, if it was wrong, what answers it (UCI). */
  played: string[]
  san: string | null
  /** A tactic's solution (UCI), from the student's first move. */
  solution: string[]
  /** The engine's best moves in a quiet position. `moves` is the line in UCI. */
  lines: (Analysis['lines'][number] & { moves: string[] })[]
  /** What was played from a quiet position in the game it's from, and what that allowed. */
  game: { text: string; moves: string[] } | null
}

export interface Round {
  id: string
  of: number
  /** Right or wrong, for each position answered. */
  marks: boolean[]
  done: boolean
  /** The one to answer. Once `said` is set, that much was right, and a move is wanted. */
  position: { number: number; fen: string; side: Side; said: boolean | null } | null
  /** How the position just answered went. */
  result: Result | null
  /** These are only there once it's done. */
  tally: Tally | null
  results: Result[]
  /** The last rounds' scores, this one's included, oldest first. */
  recent: number[]
}

export const spot = {
  summary: () => request<Summary>('/spot'),
  /** The round being played, or the last one. */
  round: () => request<Round | null>('/spot/round'),
  /** A new round, or the one that's still going. */
  start: () => request<Round>('/spot/round', {}),
  say: (id: string, number: number, something: boolean, seconds: number) =>
    request<Round>(`/spot/round/${id}/say`, { number, something, seconds }),
  play: (id: string, number: number, uci: string, seconds: number) =>
    request<Round>(`/spot/round/${id}/play`, { number, uci, seconds }),
}
