import { useEffect, useState } from 'react'
import * as api from './api'
import { dueLines, newLines, refOf, runAddress, type Mode, type Queue } from './lines'

/** A line the session goes on to. `again` is one that went wrong earlier in it. */
export interface Step {
  kind: 'review' | 'learn' | 'again'
  course: string
  line: string
  /** Empty if it's in another course, whose lines aren't here to look it up in. */
  title: string
}

/** What a session does after the line on the board: the lines that are waiting, then the ones that went wrong, once
 * more, then, in a course, the next new one. */
export function useQueue(
  course: api.Course, line: api.CourseLine, mode: Mode, queue: Queue, run: { status: string; recorded: api.Recorded | null; missed: number[] },
) {
  const [due, setDue] = useState<api.NextLine[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const find = () => {
    setError(null)
    api.next().then((found) => setDue(found.due), (e: Error) => setError(e.message))
  }
  const saved = run.recorded !== null
  useEffect(() => {
    if (queue.everything && mode === 'review') find()
  }, [saved])

  const here = refOf(course.id, line.id)
  const inCourse = (kind: Step['kind'], l: api.CourseLine): Step => ({ kind, course: course.id, line: l.id, title: l.title })
  const waiting: Step[] | null = queue.lines
    ? queue.lines.flatMap((id) => course.lines.filter((l) => l.id === id).map((l) => inCourse(l.progress ? 'review' : 'learn', l)))
    : queue.everything
      ? due && due.map(({ course, line, title }) => ({ kind: 'review', course, line, title }))
      : dueLines(course).map((l) => inCourse('review', l))
  const putOff = (s: Step) => queue.skipped.indexOf(refOf(s.course, s.line)) // -1 for one that wasn't, so those go first
  const rest = waiting
    ?.filter((s) => refOf(s.course, s.line) !== here && !queue.again.includes(refOf(s.course, s.line)))
    .sort((a, b) => putOff(a) - putOff(b))

  const others = queue.again.filter((ref) => ref !== here)
  const ended = run.status === 'done' && mode === 'review'
  // Played from memory, a line comes off the list, or goes on the end of it. Seeing its moves again changes nothing.
  const again = mode === 'learn' ? queue.again : ended && run.missed.length > 0 ? [...others, here] : others
  const onceMore = (ref: string): Step => {
    const [c, l] = ref.split(':')
    return { kind: 'again', course: c, line: l, title: (c === course.id && course.lines.find((x) => x.id === l)?.title) || '' }
  }
  const fresh = queue.everything || queue.lines ? undefined : newLines(course)[0]
  /** Undefined while it isn't known, null when there's nothing left. */
  const next: Step | null | undefined =
    rest && (rest[0] ?? (again.length > 0 ? onceMore(again[0]) : fresh ? inCourse('learn', fresh) : null))

  const to = (step: Step, changes: Partial<Queue>) => {
    const ref = refOf(step.course, step.line)
    return runAddress(step.course, step.line, step.kind === 'learn' ? 'learn' : 'review', {
      ...queue,
      lines: queue.lines && (rest ?? []).map((s) => s.line).filter((id) => id !== step.line),
      again,
      skipped: queue.skipped.filter((r) => r !== ref && r !== here),
      ...changes,
    })
  }

  /** The address that puts this line off until the others are done; null if there are no others. */
  const skip = () => {
    if (!rest || mode === 'learn' || ended) return null
    const off = [...queue.skipped.filter((r) => r !== here), here]
    if (rest.length > 0) {
      const ref = refOf(rest[0].course, rest[0].line)
      return to(rest[0], {
        again: queue.again,
        ...(queue.lines ? { lines: [...rest.slice(1).map((s) => s.line), line.id] } : { skipped: off.filter((r) => r !== ref) }),
      })
    }
    if (others.length === 0) return null
    return to(onceMore(others[0]), {
      ...(queue.again.includes(here)
        ? { again: [...others, here] }
        : queue.lines ? { lines: [line.id] } : { skipped: off }),
    })
  }

  return {
    next,
    nextTo: next ? to(next, {}) : null,
    skipTo: skip(),
    /** Lines still to do, this one included until it's done. */
    left: rest && (ended ? rest.length + again.length : rest.length + others.length + 1),
    /** The rest of the session, for another run of this same line. */
    queue: { ...queue, again },
    /** What went wrong asking what's due, if that's why the next line isn't known. */
    stuck: due === null ? error : null,
    lookAgain: find,
  }
}
