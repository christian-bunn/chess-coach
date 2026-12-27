import { request } from '../../api'
import type { Side } from '../../board/game'
import type { GameSummary } from '../games/api'

// Types mirror backend/app/guess.py and backend/app/routes/guess.py.

/** How a guess compares with the game's move: the same, stronger, as good, a little worse, clearly worse. */
export type Verdict = 'same' | 'better' | 'equal' | 'little' | 'clear'

/** The best time through a game, guessing one side's moves. */
export interface Best extends Record<Verdict, number> {
  game: string
  side: Side
  score: number
  /** The most those guesses could have scored. */
  of: number
  /** To the end of the game, and not stopped early. */
  finished: boolean
  at: string
  /** How often it's been gone through. */
  times: number
}

export interface Round {
  game: GameSummary
  /** Where it starts, if not from the normal position. */
  fen: string | null
  moves: string[]
  /** Which of the moves each side is asked for (0 = the first). */
  asked: Record<Side, number[]>
  best: Record<Side, Best | null>
  points: Record<Verdict, number>
  /** A game that's stopped before this many guesses isn't kept. */
  handful: number
}

export interface Answer {
  verdict: Verdict
  points: number
  title: string
  text: string[]
  /** "17.Qh5", and the game's move. */
  guess: string
  played: string
  /** The answer that shows what's wrong with the guess (UCI). */
  reply: string | null
}

export interface Saved {
  recorded: boolean
  beaten: boolean
  before: Best | null
  best: Best | null
}

const at = (id: string) => `/guess/${encodeURIComponent(id)}`

export const guess = {
  scores: () => request<{ best: Best[] }>('/guess'),
  round: (id: string) => request<Round>(at(id)),
  attempt: (id: string, ply: number, uci: string) => request<Answer>(`${at(id)}/attempt`, { ply, uci }),
  result: (id: string, body: { side: Side; verdicts: Verdict[]; finished: boolean; seconds: number }) =>
    request<Saved>(`${at(id)}/result`, body),
}
