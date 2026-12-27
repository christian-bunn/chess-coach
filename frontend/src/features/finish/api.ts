import { request } from '../../api'
import type { Side } from '../../board/game'
import type { Hint, Reply } from '../endgames/api'

// Types mirror backend/app/finish.py and backend/app/routes/finish.py.

/** A position from one of the student's games that was won and wasn't won, to play out until it is. */
export interface Drill {
  id: string
  /** The student is to move. */
  fen: string
  color: Side
  /** What converts it: checkmate and nothing else, or an overwhelming lead that's held will do too. */
  goal: 'mate' | 'hold'
  /** The game it's from, or null if that isn't kept here any more, and how many of its moves had been played. */
  game: string | null
  ply: number
  /** The number of the move to play. */
  move: number
  opponent: string | null
  outcome: 'draw' | 'loss'
  played_at: string | null
  /** The student's next move in the game, if there was one. */
  played_san: string | null
  due: string
  is_due: boolean
  mastered: boolean
  /** Won at the first try this many times in a row. */
  streak: number
  /** Tries, and those that won it. */
  reviews: number
  wins: number
}

export interface Against { id: string; name: string; rating: number }

export interface DrillDetail extends Drill {
  against: Against
  /** The most moves the student may take. */
  budget: number
  /** An overwhelming lead is winning chances of `overwhelming` % or more, after `hold` of the student's moves in a row. */
  hold: number
  overwhelming: number
}

export interface DrillList {
  /** The soonest due first. */
  drills: Drill[]
  summary: { total: number; due: number; mastered: number; next_due: string | null }
}

export interface Verdict {
  status: 'on_track' | 'reached' | 'slipped' | 'drawn' | 'lost' | 'out_of_moves'
  reason: string
  message: string
  /** The student's winning chances, 0 to 100. */
  chance: number
  /** How many of the student's moves in a row have left an overwhelming lead. */
  held: number
  moves_made: number
  reply: string | null
  better: string | null
}

const at = (id: string) => `/finish/${encodeURIComponent(id)}`

export const finish = {
  /** Every drill, after looking for new ones in the games analysed since last time. */
  list: () => request<DrillList>('/finish'),
  drill: (id: string) => request<DrillDetail>(at(id)),
  move: (id: string, moves: string[], uci: string, bot: string) =>
    request<{ san: string; reply: Reply | null; verdict: Verdict }>(`${at(id)}/move`, { moves, uci, bot }),
  hint: (id: string, moves: string[]) => request<Hint>(`${at(id)}/hint`, { moves }),
  result: (id: string, body: { converted: boolean; clean: boolean; seconds: number }) => request<Drill>(`${at(id)}/result`, body),
  remove: (id: string) => request<{ removed: boolean }>(at(id), undefined, undefined, 'DELETE'),
}
