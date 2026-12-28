import { request } from '../api'
import type { ReviewSnapshot } from '../board/game'

export type PhaseName = 'opening' | 'middlegame' | 'endgame'

/** Why a move was a mistake, as far as it can be shown on the board (backend/app/insights.py). */
export interface Mistake {
  ply: number
  /** "14.Nxe5" */
  move: string
  phase: PhaseName
  kind: string
  theme: string | null
  text: string
}

/** What a game says about how the student played (insights.game_report). */
export interface GameReport {
  accuracy: number | null
  opponent_accuracy: number | null
  phases: Record<PhaseName, { accuracy: number | null; moves: number }>
  /** The other side's play in the same three parts. */
  opponent_phases?: Record<PhaseName, { accuracy: number | null; moves: number }>
  /** The move that decided it, or null when no single one did. Its chances are the student's. */
  turning_point: { ply: number; move: string; by: 'you' | 'opponent'; before: number; after: number; text: string } | null
  mistakes: Mistake[]
  /** The one thing to work on, with a page to practise it on. */
  focus: { id: string; title: string; text: string; advice: string; practice: string; ply: number | null }
}

export const fetchReport = (snapshot: ReviewSnapshot, signal?: AbortSignal) =>
  request<GameReport>('/analyse/report', { snapshot }, signal)
