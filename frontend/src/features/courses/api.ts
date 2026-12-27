import { request, type MoveGrade } from '../../api'
import type { Side } from '../../board/game'

/** How far the student has got in a course (mirrors backend/app/courses.py CourseProgress.summary). */
export interface Counts {
  total: number
  learned: number
  new: number
  due: number
  mastered: number
  /** When the first of the learned lines is due (in the past if one is waiting); null if none is learned. */
  next_due: string | null
}

interface About {
  id: string
  name: string
  side: Side
  level: string
  description: string
  /** Who it's for. */
  suits: string
  plan: string
  /** The moves (UCI) to the position it's known by. */
  position: string[]
}

export interface CourseInfo extends About, Counts {
  chapters: number
}

export interface LineProgress {
  learned: string
  due: string
  /** Reviews in a row without a mistake. */
  streak: number
  reviews: number
  lapses: number
  last_mistakes: number | null
}

export interface CourseLine {
  id: string
  title: string
  /** Index into the course's chapters. */
  chapter: number
  moves: string[]
  sans: string[]
  /** Indexes of the opponent's moves that are mistakes: the line shows how to punish them. */
  traps: number[]
  /** What each move does, from the board and the engine. */
  notes: string[]
  /** The plan behind each move, written for the course ("" for some of the opponent's). */
  ideas: string[]
  /** What to do from the line's last position. */
  closing: string
  /** Null while the line is new. */
  progress: LineProgress | null
}

export interface Course extends About {
  chapters: string[]
  intros: string[]
  lines: CourseLine[]
  summary: Counts
}

/** A line to do next, in any course (mirrors backend/app/courses.py NextUp). */
export interface NextLine {
  /** One that's due, the next in a course under way, or the first of a new course. */
  kind: 'review' | 'learn' | 'start'
  course: string
  name: string
  line: string
  title: string
}

export interface Recorded {
  line: LineProgress
  /** Whether a run from memory was a review: only if the line was due. */
  counted: boolean
}

/** Where a game and the courses parted (mirrors backend/app/courses.py Parting). */
export interface Parting {
  /** Who played a move no line has; or the game went right through a line, or stopped while it was still in one. */
  who: 'you' | 'opponent' | 'whole' | 'ended'
  /** How many of the game's moves the courses have. The move that left is the next one. */
  ply: number
  /** How many of those were the student's. */
  followed: number
  /** The game got there by another order of moves than the lines have. */
  reordered: boolean
  /** The move that left (UCI). */
  played: string | null
  /** What the courses have there instead, and why. */
  expected: { uci: string; san: string; why: string }[]
  /** The student has learned a line of the courses it's about. */
  begun: boolean
  /** The lines that go through there, the one to practise first. */
  lines: { course: string; name: string; line: string; title: string; learned: boolean }[]
}

const line = (course: string, id: string) => `/courses/${course}/lines/${id}`

export const list = () => request<CourseInfo[]>('/courses')
export const get = (id: string) => request<Course>(`/courses/${id}`)
/** What to do next, and every line that's due, the one that has waited longest first. */
export const next = () => request<{ next: NextLine | null; due: NextLine[] }>('/courses/next')
/** Mark a line learned: it's due straight away, to play from memory. */
export const learn = (course: string, id: string, seconds: number) =>
  request<{ line: LineProgress }>(`${line(course, id)}/learn`, { seconds }).then((r): Recorded => ({ line: r.line, counted: false }))
/** Record a run from memory. */
export const review = (course: string, id: string, mistakes: number, seconds: number) =>
  request<Recorded>(`${line(course, id)}/review`, { mistakes, seconds })
/** Put a line back to new. */
export const forget = (course: string, id: string) =>
  request<{ summary: Counts }>(line(course, id), undefined, undefined, 'DELETE')
/** Put a whole course back to new. The backend keeps what was learned in a file beside the new one. */
export const forgetAll = (course: string) =>
  request<{ summary: Counts }>(`/courses/${course}/progress`, undefined, undefined, 'DELETE')
export const grade = (moves: string[]) => request<MoveGrade>('/grade', { moves })
/** Where a game (from the normal start) parted from the courses, null if it never entered one; and when the line it's
 * about is due again, if this game is what brought it back. */
export const check = (moves: string[], color: Side, signal?: AbortSignal) =>
  request<{ parting: Parting | null; back: string | null }>('/courses/check', { moves, color }, signal)
