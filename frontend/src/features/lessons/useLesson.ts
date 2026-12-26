import { useEffect, useRef, useState } from 'react'
import { play } from '../../board/sounds'
import { lessonsApi, type Lesson, type StepResult } from './api'

/** How long the student's own move stands before the reply is played. */
const REPLY_AFTER = 550

/** Where a step has got to. */
interface Attempt {
  phase: 'ask' | 'busy' | 'wrong' | 'right'
  /** The student's own right moves in this step. */
  mine: string[]
  /** The moves on the board, from the step's position: the good ones, then a wrong one while it's being looked at. */
  line: string[]
  settled: string[]
  found: string[]
  /** The square, option or move that was wrong. */
  bad: string | null
  picked: number[]
  refutation: string | null
  message: string
  prompt: string
  hint: string
  hinted: boolean
  shown: string[]
}

const fresh = (prompt: string, hint: string): Attempt => ({
  phase: 'ask', mine: [], line: [], settled: [], found: [], bad: null, picked: [], refutation: null, message: '',
  prompt, hint, hinted: false, shown: [],
})

/** Going through a lesson: one step at a time, marked by the server, picked up where it was left. */
export function useLesson(lesson: Lesson) {
  const [index, setIndex] = useState(() => Math.min(lesson.progress.step, lesson.steps.length - 1))
  const [resumed, setResumed] = useState(index > 0)
  const step = lesson.steps[index]
  const [attempt, setAttempt] = useState(() => fresh(step.text, step.hint))
  const [finished, setFinished] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const missed = useRef(new Set<number>())
  const opened = useRef(Date.now())
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const go = (to: number) => {
    window.clearTimeout(timer.current)
    setIndex(to)
    setAttempt(fresh(lesson.steps[to].text, lesson.steps[to].hint))
    setError(null)
  }
  const change = (next: Partial<Attempt>) => setAttempt((a) => ({ ...a, ...next }))
  const fail = (e: Error) => {
    setError(e.message)
    setAttempt((a) => ({ ...a, phase: 'ask', line: a.settled }))
  }
  const mark = (answer: string[], then: (result: StepResult) => void) => {
    setError(null)
    lessonsApi.check(lesson.id, index, answer).then(then, fail)
  }
  const wrong = () => missed.current.add(index)

  const tap = (square: string) => {
    if (attempt.phase === 'busy' || attempt.phase === 'right' || attempt.found.includes(square)) return
    change({ phase: 'busy', bad: null })
    // One tap at a time, so what's said is about that tap.
    mark([...attempt.found, square], (r) => {
      if (r.extra.length) wrong()
      else play(r.done ? 'capture' : 'move')
      change({ phase: r.done ? 'right' : r.extra.length ? 'wrong' : 'ask', found: r.found, bad: r.extra[0] ?? null, message: r.message })
    })
  }

  const choose = (option: number) => {
    if (attempt.phase === 'busy' || attempt.phase === 'right' || attempt.picked.includes(option)) return
    change({ phase: 'busy' })
    mark([String(option)], (r) => {
      if (!r.correct) wrong()
      else play('move')
      setAttempt((a) => ({ ...a, phase: r.done ? 'right' : 'wrong', picked: [...a.picked, option], message: r.message }))
    })
  }

  const move = (uci: string) => {
    if (attempt.phase !== 'ask') return
    const line = [...attempt.settled, uci]
    change({ phase: 'busy', line, shown: [], message: '' })
    mark([...attempt.mine, uci], (r) => {
      if (!r.correct) {
        wrong()
        change({ phase: 'wrong', bad: uci, refutation: r.refutation, message: r.message })
        return
      }
      const settle = () => setAttempt((a) => ({
        ...a, phase: r.done ? 'right' : 'ask', mine: [...a.mine, uci], line: r.played, settled: r.played, bad: null,
        message: r.message, prompt: r.prompt ?? a.prompt, hint: r.hint ?? a.hint, hinted: false,
      }))
      if (r.played.length > line.length) timer.current = window.setTimeout(settle, REPLY_AFTER)
      else settle()
    })
  }

  /** Put a wrong move back. */
  const retry = () => setAttempt((a) => ({ ...a, phase: 'ask', line: a.settled, bad: null, refutation: null, message: '' }))

  const showMe = () => {
    wrong()
    lessonsApi.solution(lesson.id, index, attempt.mine.length).then(
      (shown) => setAttempt((a) => ({ ...a, phase: 'ask', line: a.settled, bad: null, refutation: null, message: '', shown })), fail,
    )
  }

  const finish = () => {
    // A lesson left open all afternoon didn't take all afternoon.
    const seconds = Math.min((Date.now() - opened.current) / 1000, 30 * 60)
    lessonsApi.finish(lesson.id, lesson.steps.length - missed.current.size, seconds).then(() => {
      play('end')
      setFinished(true)
    }, fail)
  }

  const next = () => {
    setResumed(false)
    if (index === lesson.steps.length - 1) {
      finish()
      return
    }
    go(index + 1)
    lessonsApi.place(lesson.id, index + 1).catch(() => {}) // only where to pick it up; the lesson goes on
  }

  const restart = () => {
    missed.current.clear()
    opened.current = Date.now()
    setResumed(false)
    setFinished(false)
    go(0)
    lessonsApi.place(lesson.id, 0).catch(() => {})
  }

  return {
    step, index, attempt, finished, error, resumed, firstTry: lesson.steps.length - missed.current.size,
    tap, choose, move, retry, showMe, next, restart, hint: () => change({ hinted: true }),
  }
}
