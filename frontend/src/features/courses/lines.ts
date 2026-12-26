import type { Course, CourseLine } from './api'

/** How a line is run: with its moves shown, or from memory. */
export type Mode = 'learn' | 'review'

/** Reviews in a row without a mistake that make a line mastered (as in backend/app/puzzles.py). */
export const MASTERED = 4

export const isDue = (line: CourseLine) => line.progress !== null && new Date(line.progress.due).getTime() <= Date.now()

/** The lines that are due, the one that has waited longest first. */
export const dueLines = (course: Course) =>
  course.lines.filter(isDue).sort((a, b) => new Date(a.progress!.due).getTime() - new Date(b.progress!.due).getTime())

export const newLines = (course: Course) => course.lines.filter((l) => !l.progress)

/** Lines learned since midnight. */
export const learnedToday = (course: Course) =>
  course.lines.filter((l) => l.progress && new Date(l.progress.learned).toDateString() === new Date().toDateString()).length

export const isMine = (course: Course, at: number) => (at % 2 === 0) === (course.side === 'white')

/** How many moves two lines have in common from the start. */
function shared(a: string[], b: string[]): number {
  let n = 0
  while (n < a.length && a[n] === b[n]) n++
  return n
}

/** How much of a new line the student knows already, from the other lines they've learned. */
export const known = (course: Course, line: CourseLine) =>
  Math.max(0, ...course.lines.filter((l) => l.progress && l.id !== line.id).map((l) => shared(line.moves, l.moves)))

/** Where a line leaves the ones listed before it: the move that makes it a line of its own. For the first one, where
 * the others will leave it. */
export function branch(course: Course, line: CourseLine): number {
  const others = course.lines.filter((l) => l.chapter === line.chapter && l.id !== line.id)
  if (others.length === 0) return Math.min(4, line.moves.length - 1)
  return Math.min(line.moves.length - 1, Math.max(...others.map((l) => shared(line.moves, l.moves))))
}

/** Moves from `start` on, numbered: "5...Ne7 6.Nxe5 Ng6". */
export function movesFrom(sans: string[], start: number): string {
  return sans
    .slice(start)
    .map((san, k) => {
      const i = start + k
      if (i % 2 === 0) return `${i / 2 + 1}.${san}`
      return k === 0 ? `${(i + 1) / 2}...${san}` : san
    })
    .join(' ')
}

/** "5.d5" or "5...Ne7", as the notes write moves. */
export const label = (at: number, san: string) => movesFrom([...Array(at).fill(''), san], at)

/** What a session goes on to after the line on the board. It lives in the address, so a reload keeps it. Lines of any
 * course are written "course:line" (see refOf). */
export interface Queue {
  /** Whatever is due, in any course. */
  everything: boolean
  /** Only these lines of this course (their ids), due or not; null if the session isn't about a set of lines. */
  lines: string[] | null
  /** Lines that went wrong, to play once more before the session ends. */
  again: string[]
  /** Lines put off until the others are done. */
  skipped: string[]
}

export const refOf = (course: string, line: string) => `${course}:${line}`

/** The address of a run. */
export function runAddress(course: string, line: string, mode: Mode, queue: Partial<Queue> = {}): string {
  const { everything = false, lines = null, again = [], skipped = [] } = queue
  return [
    `/learn/courses/${course}?line=${line}&mode=${mode}`,
    everything && 'everything=1',
    lines && `lines=${lines.join(',')}`, // empty on a chapter's last line, which is still part of that session
    again.length > 0 && `again=${again.join(',')}`,
    skipped.length > 0 && `skipped=${skipped.join(',')}`,
  ].filter(Boolean).join('&')
}

/** The rest of the session, from an address made by runAddress. */
export function queueFrom(query: URLSearchParams): Queue {
  const list = (name: string) => (query.get(name) ?? '').split(',').filter(Boolean)
  return {
    everything: query.has('everything'), lines: query.has('lines') ? list('lines') : null, again: list('again'), skipped: list('skipped'),
  }
}

export const count = (n: number, thing: string) => `${n} ${thing}${n === 1 ? '' : 's'}`
