import { request } from '../../api'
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
  example: { game: string; ply: number; move: string; opponent: string; played_at: string | null; text: string }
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
}

export const fetchOverview = () => request<Overview>('/analyse/overview')
