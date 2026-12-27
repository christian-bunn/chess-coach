import { request } from '../../api'
import type { GameSummary } from '../games/api'

// Types mirror backend/app/routes/home.py, and the today, profile and progress modules behind it.

export type TaskKind =
  | 'mistakes' | 'lines' | 'openings' | 'tactics' | 'game' | 'new-line' | 'lesson' | 'endgame' | 'mate' | 'vision' | 'run' | 'finish'
  | 'safe' | 'spot'

export interface Task {
  /** The kind, and what it's about if there's a choice: "game", "tactics:fork". */
  id: string
  kind: TaskKind
  title: string
  why: string
  /** About how long the whole of it takes. */
  minutes: number
  amount: number
  done: number
  complete: boolean
  page: string
}

export interface Plan {
  day: string
  minutes: number
  /** Tasks finished, out of `total`. */
  done: number
  total: number
  finished: boolean
  /** The id of the first task that isn't finished. */
  next: string | null
  text: string
  tasks: Task[]
  /** One more thing, offered when the plan is finished. */
  extra: Task | null
}

export interface Profile {
  level: string
  minutes: number
  days: number
  focus: string
  /** Whether setup has been done, or skipped. */
  finished: boolean
}

export interface Choice {
  id: string
  name: string
  description: string
}

export interface ProfileOptions {
  levels: Choice[]
  focuses: Choice[]
  minutes: number[]
  days: number[]
}

export interface Streak {
  current: number
  longest: number
  today: boolean
  last: string | null
  text: string
}

export interface Week {
  start: string
  /** Monday to Sunday. */
  done: boolean[]
  days: number
  days_goal: number
  minutes: number
  minutes_goal: number
  met: boolean
  text: string
}

export interface RatingNow {
  rating: number | null
  /** How far it has moved lately, or null if there's nothing to compare. */
  change: number | null
}

export interface Milestone {
  id: string
  group: 'play' | 'tactics' | 'learn' | 'habit'
  title: string
  description: string
  value: number
  goal: number
  /** How far along, 0 to 1. */
  fraction: number
  /** The same in words: "34 of 50". */
  note: string
  /** The day it was reached. */
  reached: string | null
}

export interface Home {
  profile: Profile
  /** What to ask first, until that's been done. */
  setup: ProfileOptions | null
  plan: Plan | null
  streak: Streak
  week: Week
  ratings: { days: number; tactics: RatingNow; playing: RatingNow }
  /** The ones reached today. */
  milestones: Milestone[]
  /** The game played or brought in most recently, if there is one. */
  last_game?: GameSummary | null
}

export interface Point {
  day: string
  value: number
}

export interface Series {
  points: Point[]
  best: number | null
  latest: number | null
}

export interface KindTotal {
  kind: string
  count: number
  minutes: number
  /** 0 to 1, or null where there's nothing to pass or fail. */
  success: number | null
}

export type Period = 'week' | 'month' | 'all'

export interface Progress {
  today: string
  minutes_a_day: number
  streak: Streak
  week: Week
  charts: Record<'tactics' | 'playing' | 'accuracy' | 'accuracy_average' | 'survival' | 'sprint', Series> &
    /** The share of threat checks spotted, game by game, and over the last ten. Absent from an older server. */
    Partial<Record<'threats' | 'threats_average', Series>>
  calendar: { day: string; count: number; minutes: number }[]
  totals: Record<Period, KindTotal[]>
  milestones: Milestone[]
}

/** What the student's games say about their play: the part of insights.overview (backend/app/insights.py) that
 * Progress shows. Analyse has all of it. */
/** Wins, draws and losses over some games. */
export interface Tally { games: number; wins: number; draws: number; losses: number }

export interface GamesSay {
  /** How many games it's from. */
  games: number
  /** Said when that's too few to be sure. */
  note: string | null
  /** The most costly first. */
  weaknesses: { id: string; title: string; text: string; practice: string }[]
  phases: {
    phases: Record<'opening' | 'middlegame' | 'endgame', { accuracy: number | null; games: number }>
    text: string
  }
  /** Games played without the coach's help, by the colour the student had. */
  results?: { white: Tally; black: Tally }
  openings?: (Tally & { name: string; color: 'white' | 'black' })[]
}

export const homeApi = {
  get: () => request<Home>('/home'),
  /** Different tasks for today, keeping the ones that are finished. */
  anotherPlan: () => request<Plan>('/home/plan', {}),
  profile: () => request<{ profile: Profile; options: ProfileOptions }>('/home/profile'),
  /** Save some answers; today's plan is made again if they change what fits. */
  saveProfile: (answers: Partial<Profile>) => request<Home>('/home/profile', answers),
  progress: () => request<Progress>('/home/progress'),
  gamesSay: () => request<GamesSay>('/analyse/overview'),
  /** Today's puzzle, the same all day, and whether it's been answered. */
  dailyPuzzle: () => request<{ puzzle: { id: string }; done: boolean }>('/tactics/daily'),
}
