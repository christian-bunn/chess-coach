import { request } from '../../api'
import type { Side } from '../../board/game'
import type { Walk } from '../../board/walk'

// Mirrors backend/app/routes/tactics.py.

export type RunMode = 'survival' | 'sprint'
export type Mode = 'rated' | 'theme' | RunMode
/** How hard rated puzzles are, beside the student's rating. */
export type Level = 'easier' | 'normal' | 'harder'

export interface ThemeTag {
  tag: string
  name: string
}

/** A puzzle with its solution: moves[0] is the opponent's, played for them, then the student's and the replies in turn. */
export interface TacticsPuzzle {
  id: string
  /** Before the opponent's move. */
  fen: string
  moves: string[]
  rating: number
  /** The student's side. */
  side: Side
  /** The one that says most about it first. */
  themes: ThemeTag[]
}

/** With what to say about it. */
export interface FullPuzzle extends TacticsPuzzle {
  about: string
  /** The first hint. */
  idea: string
  /** What it was about, for afterwards. */
  story: string[]
  /** It has been answered before, so it doesn't move the rating. */
  seen: boolean
  /** And it was missed. */
  again: boolean
}

export interface Verdict {
  /** close: a good move, but the puzzle wants a better one. It isn't counted as a miss. */
  result: 'right' | 'close' | 'wrong'
  text: string
  /** After a wrong move, the opponent's best answer (UCI). */
  reply: string | null
}

export interface Answer {
  /** Every move right at the first try. */
  solved: boolean
  hinted: boolean
  seconds: number
  /** The whole line was entered before a piece moved. Left out otherwise. */
  calculated?: boolean
}

export interface Recorded {
  rating: number
  /** Null if the puzzle didn't count for the rating. */
  change: number | null
  settled: boolean
  /** Days until a missed puzzle comes back. */
  back_in: number | null
  next: FullPuzzle | null
}

export interface ThemeRecord extends ThemeTag {
  what: string
  puzzles: number
  done: number
  solved: number
  /** Solved at the first try lately, 0 to 1. Null until enough have been done to say. */
  success: number | null
  rating: number | null
  weak: boolean
}

export interface ThemePage extends ThemeRecord {
  spot: string[]
  own_rating: number
  /** `played`: whether `move` is already made in `fen`; if not, it's the one to make. */
  example: { puzzle: string; side: Side; fen: string; move: string; played: boolean; squares: string[]; caption: string } | null
  /** Where the idea is taught: a lesson, or a checkmate pattern. */
  learn: { to: string; title: string } | null
}

export interface ThemeGroup {
  id: string
  name: string
  about: string
  themes: ThemeRecord[]
}

/** A puzzle that was answered, and how it went. */
export interface HistoryEntry {
  at: string
  /** Solved at the first try, without a hint. */
  ok: boolean
  seconds: number | null
  mode: Mode | null
  /** It had been answered before. */
  again: boolean
  /** Found, but with a hint. (Older entries don't say, and read as missed.) */
  hinted?: boolean
  /** The whole line was entered before a piece moved. (Older entries don't say.) */
  calculated?: boolean
  puzzle: TacticsPuzzle
}

/** A finished run. */
export interface PastRun { at: string; score: number; seconds: number | null }

export interface Overview {
  rating: number
  /** False until the first rated puzzle: the rating is a guess. */
  rated: boolean
  /** False while the rating still moves in big steps. */
  settled: boolean
  history: { at: string; rating: number }[]
  today: { done: number; solved: number }
  /** Missed puzzles that are due to be tried again, up to a sitting's worth. */
  missed: number
  runs: Record<RunMode, { best: number | null; played: number; /** The last ones, oldest first. */ recent: PastRun[] }>
  weak: string[]
  groups: ThemeGroup[]
  total: number
}

const themes = (tags: string[]) => tags.map((t) => `theme=${encodeURIComponent(t)}`).join('&')

export const tactics = {
  overview: () => request<Overview>('/tactics'),
  theme: (tag: string) => request<ThemePage>(`/tactics/themes/${encodeURIComponent(tag)}`),
  /** The puzzle to do now: a rated one, or with `tags` one of those themes. The same one until it has a result. */
  next: (tags: string[], level: Level = 'normal') =>
    request<FullPuzzle | null>(`/tactics/next${tags.length ? `?${themes(tags)}` : level === 'normal' ? '' : `?level=${level}`}`),
  /** The puzzle of the day, and whether it has been answered today. */
  daily: () => request<{ puzzle: FullPuzzle; done: boolean }>('/tactics/daily'),
  /** Puzzles that have been answered, the last one first. `total` counts all there are of the kind asked for. */
  history: (only: 'missed' | 'solved' | null, offset: number, limit: number) =>
    request<{ total: number; entries: HistoryEntry[] }>(`/tactics/history?limit=${limit}&offset=${offset}${only ? `&only=${only}` : ''}`),
  missed: () => request<FullPuzzle[]>('/tactics/missed'),
  puzzles: (ids: string[]) =>
    request<FullPuzzle[]>(`/tactics/puzzles?${ids.map((id) => `id=${encodeURIComponent(id)}`).join('&')}`),
  /** Why the solution works, a move at a time. It takes the engine a few seconds the first time. */
  why: (id: string, signal?: AbortSignal) => request<Walk>(`/tactics/puzzles/${id}/why`, undefined, signal),
  /** Whether a move that isn't in the solution will do anyway. `answer`: which of the student's moves it is, from 0. */
  check: (id: string, answer: number, uci: string, signal?: AbortSignal) =>
    request<Verdict>(`/tactics/puzzles/${id}/check`, { answer, uci }, signal),
  result: (
    id: string, mode: Mode, answer: Answer,
    { tags = [], level = 'normal', more = false }: { tags?: string[]; level?: Level; more?: boolean } = {},
  ) => request<Recorded>(`/tactics/puzzles/${id}/result`, { mode, ...answer, theme: tags, level, more }),
  startRun: (mode: RunMode) => request<{ puzzles: TacticsPuzzle[]; best: number | null }>(`/tactics/runs/${mode}/start`, {}),
  finishRun: (mode: RunMode, score: number, seconds: number) =>
    request<{ best: number | null; record: boolean; recent: number[] }>(`/tactics/runs/${mode}/finish`, { score, seconds }),
}
