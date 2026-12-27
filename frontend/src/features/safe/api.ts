import { request } from '../../api'
import type { Side } from '../../board/game'

// Types mirror backend/app/safe.py and backend/app/routes/safe.py.

/** A move from one of the student's games, before it's played. */
export interface Question {
  id: string
  /** The student is to move. */
  fen: string
  color: Side
  /** What they played. */
  uci: string
  /** The same with its number: "14.Nxe5". */
  label: string
  /** The opponent's move just before it, if there was one. */
  before: string | null
  opponent: string | null
  move: number
}

/** What there is to say once it's been answered. */
export interface Truth {
  safe: boolean
  text: string
  /** The move, and the moves that show what the text says (UCI). */
  line: string[]
  /** The game it's from, or null if that isn't kept here any more, and how many of its moves had been played. */
  game: string | null
  ply: number
}

export interface Tally {
  at: string
  right: number
  of: number
  /** Unsafe moves that were caught, of `unsafe`; safe ones that were trusted, of `safe`. */
  caught: number
  unsafe: number
  trusted: number
  safe: number
}

export interface Done extends Tally {
  missed: { question: Question; truth: Truth }[]
}

export interface Summary {
  /** Moves waiting to be asked: new, or answered wrong and due again (`due` of them). */
  ready: number
  due: number
  /** Whether there are enough of both sorts for a round. */
  enough: boolean
  rounds: number
  last: Tally | null
}

export interface Said { id: string; safe: boolean }

export const safe = {
  /** How things stand, after looking for new moves in the games analysed since last time. */
  overview: () => request<Summary>('/safe'),
  /** The same for a card on another page: quick, because only a few new games are read at a time. */
  summary: () => request<Summary>('/safe/summary'),
  /** The ids of a new round, in order. */
  start: () => request<{ ids: string[] }>('/safe/questions', {}),
  /** A question, once the engine has taken a longer look at it. It can be another one than was asked for, or none. */
  check: (id: string, round: string[]) => request<{ question: Question | null }>('/safe/check', { id, round }),
  answer: (id: string, said: boolean) => request<Truth & { right: boolean }>(`/safe/${encodeURIComponent(id)}/answer`, { safe: said }),
  done: (answers: Said[], seconds: number) => request<Done>('/safe/done', { answers, seconds }),
}
