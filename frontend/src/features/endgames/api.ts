import { request } from '../../api'
import type { Side } from '../../board/game'

export interface Progress {
  attempts: number
  wins: number
  clean: number
  streak: number
  due: string | null
  last_seen: string | null
  is_due: boolean
  mastered: boolean
  /** The fewest moves a win without help has taken. Null until there's been one, and always for a draw or a pattern. */
  best_moves: number | null
}

/** `done`: how many have been solved, or won or held, at least once. */
export interface Summary { total: number; tried: number; done: number; due: number; mastered: number }

/** What to do next: a review that's due, or else the next new one. */
export interface Next { kind: 'endgame' | 'mate'; id: string; title: string; why: string; due: boolean }

export type Goal = 'win' | 'draw'

export interface DrillCard {
  id: string
  title: string
  goal: Goal
  side: Side
  stretch: boolean
  fen: string
  progress: Progress
}

export interface DrillPath {
  groups: { name: string; drills: DrillCard[] }[]
  summary: Summary
  next: Next | null
}

export interface DrillDetail {
  id: string
  group: string
  title: string
  side: Side
  goal: Goal
  finish: 'mate' | 'convert' | 'hold'
  idea: string
  steps: string[]
  /** To win: the most moves the student may take. To draw: how many to hold out for. */
  budget: number
  start: { id: string; fen: string }
  progress: Progress
}

export interface Verdict {
  status: 'on_track' | 'reached' | 'slipped' | 'out_of_moves'
  reason: string
  message: string
  now: 'win' | 'draw' | 'loss'
  moves_made: number
  moves_left: number
  reply: string | null
  line: string[]
  better: string | null
}

export interface Reply { uci: string; san: string }
export interface Hint { uci: string; san: string; piece: string }
export interface Recorded { progress: Progress; summary: Summary; next: Next | null }
/** `quickest`: it took fewer moves than any run before it. */
export interface DrillRecorded extends Recorded { quickest: boolean }

export interface PatternCard {
  id: string
  name: string
  tag: string | null
  side: Side
  /** The mate itself. */
  fen: string
  last_move: string
  progress: Progress
}

export interface Exercise { fen: string; side: Side; goal: 'mate' | 'stop'; mate_in: number }

export interface PatternDetail {
  id: string
  name: string
  tag: string | null
  spot: string
  example: { fen: string; side: Side; moves: string[]; note: string }
  exercises: Exercise[]
  progress: Progress
}

export interface Tried {
  status: 'solved' | 'on_track' | 'wrong'
  san: string
  reply: Reply | null
  /** The opponent's best answer to a wrong try. */
  answer: Reply | null
  note: string | null
}

const at = (kind: 'drills' | 'mates', id: string) => `/endgames/${kind}/${encodeURIComponent(id)}`

export const endgames = {
  path: () => request<DrillPath>('/endgames'),
  /** A drill from one of its starting positions, or from a new one: not `after`, the one that's on the board now. */
  drill: (id: string, { start, after }: { start?: string; after?: string }) =>
    request<DrillDetail>(`${at('drills', id)}?${new URLSearchParams(start ? { start } : after ? { after } : {})}`),
  /** `mate_in` comes with a run's first move: the mate the engine saw from the start, or null if it saw none. */
  move: (id: string, start: string, moves: string[], uci: string) =>
    request<{ san: string; reply: Reply | null; verdict: Verdict; mate_in: number | null }>(`${at('drills', id)}/move`, { start, moves, uci }),
  hint: (id: string, start: string, moves: string[]) => request<Hint>(`${at('drills', id)}/hint`, { start, moves }),
  result: (id: string, start: string, body: { passed: boolean; clean: boolean; seconds: number; moves?: number }) =>
    request<DrillRecorded>(`${at('drills', id)}/result`, { start, ...body }),

  patterns: () => request<{ patterns: PatternCard[]; summary: Summary; next: Next | null }>('/endgames/mates'),
  pattern: (id: string) => request<PatternDetail>(at('mates', id)),
  tryMate: (id: string, position: number, moves: string[], uci: string) =>
    request<Tried>(`${at('mates', id)}/move`, { position, moves, uci }),
  mateHint: (id: string, position: number, moves: string[]) =>
    request<Hint>(`${at('mates', id)}/hint`, { position, moves }),
  mateResult: (id: string, clean: boolean, seconds: number) =>
    request<Recorded>(`${at('mates', id)}/result`, { clean, seconds }),
}
