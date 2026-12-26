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

/** Which steps have been missed so far, and the step it's true up to. */
interface Kept { step: number; missed: number[] }
const storage = (id: string) => `chess-coach.lessons.missed.${id}`

function recall(id: string): Kept | null {
  try {
    return JSON.parse(sessionStorage.getItem(storage(id)) ?? 'null') as Kept | null
  } catch {
    return null
  }
}

function remember(id: string, kept: Kept | null) {
  try {
    if (kept) sessionStorage.setItem(storage(id), JSON.stringify(kept))
    else sessionStorage.removeItem(storage(id))
  } catch {
    // Then a lesson picked up again ends without a score.
  }
}

/** Going through a lesson: one step at a time, marked by the server, picked up where it was left. */
export function useLesson(lesson: Lesson) {
  const [index, setIndex] = useState(() => Math.min(lesson.progress.step, lesson.steps.length - 1))
  /** The furthest step reached. Going back over the ones before it changes nothing that's kept. */
  const [furthest, setFurthest] = useState(index)
  /** The steps that have been left, as they were left. */
  const attempts = useRef<Record<number, Attempt>>({})
  const [resumed, setResumed] = useState(index > 0)
  const step = lesson.steps[index]
  const [attempt, setAttempt] = useState(() => fresh(step.text, step.hint))
  const [finished, setFinished] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Picked up half way with no record of how the first half went (another day, say), there's no score to give: null.
  const [missed, setMissed] = useState<number[] | null>(() => {
    const kept = recall(lesson.id)
    return kept?.step === index ? kept.missed : index === 0 ? [] : null
  })
  const firstTry = missed && lesson.steps.length - missed.length
  // What's been asked of the server. An answer that comes after the student has moved on isn't wanted any more.
  const turn = useRef(0)
  const finishing = useRef(false)
  const opened = useRef(Date.now())
  const timer = useRef(0)
  useEffect(() => () => {
    turn.current++
    window.clearTimeout(timer.current)
  }, [])
  useEffect(() => {
    if (!finished) remember(lesson.id, missed && { step: furthest, missed })
  }, [lesson.id, furthest, missed, finished])

  const go = (to: number) => {
    turn.current++
    window.clearTimeout(timer.current)
    // An answer that's still being marked is dropped, so the step goes back to how it was before it.
    attempts.current[index] = attempt.phase === 'busy' ? { ...attempt, phase: 'ask', line: attempt.settled } : attempt
    setIndex(to)
    setAttempt(attempts.current[to] ?? fresh(lesson.steps[to].text, lesson.steps[to].hint))
    setError(null)
  }
  /** Look at a step that's been reached already. It's still the furthest one that a lesson is picked up from. */
  const goTo = (to: number) => {
    if (finished || finishing.current || to === index || to < 0 || to > furthest) return
    go(to)
  }
  const change = (next: Partial<Attempt>) => setAttempt((a) => ({ ...a, ...next }))
  const fail = (e: Error) => {
    setError(e.message)
    setAttempt((a) => ({ ...a, phase: 'ask', line: a.settled }))
  }
  const mark = (answer: string[], then: (result: StepResult) => void) => {
    setError(null)
    const mine = ++turn.current
    lessonsApi.check(lesson.id, index, answer).then(
      (result) => {
        if (turn.current === mine) then(result)
      },
      (e: Error) => {
        if (turn.current === mine) fail(e)
      },
    )
  }
  // A step that was passed before has had its first try.
  const wrong = () => index === furthest && setMissed((all) => (all && !all.includes(index) ? [...all, index] : all))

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
    if (attempt.phase === 'busy' || attempt.phase === 'right') return
    wrong()
    setError(null)
    const mine = ++turn.current
    lessonsApi.solution(lesson.id, index, attempt.mine.length).then(
      (shown) => {
        if (turn.current === mine) setAttempt((a) => ({ ...a, phase: 'ask', line: a.settled, bad: null, refutation: null, message: '', shown }))
      },
      (e: Error) => {
        if (turn.current === mine) fail(e)
      },
    )
  }

  const finish = () => {
    if (finishing.current) return
    finishing.current = true
    setError(null)
    const mine = ++turn.current
    // A lesson left open all afternoon didn't take all afternoon.
    const seconds = Math.min((Date.now() - opened.current) / 1000, 30 * 60)
    lessonsApi.finish(lesson.id, firstTry, seconds).then(
      () => {
        finishing.current = false
        remember(lesson.id, null)
        if (turn.current !== mine) return
        play('end')
        setFinished(true)
      },
      (e: Error) => {
        finishing.current = false
        // The step stays as it was, with its button there to try again.
        if (turn.current === mine) setError(e.message)
      },
    )
  }

  const next = () => {
    setResumed(false)
    if (index === lesson.steps.length - 1) {
      finish()
      return
    }
    go(index + 1)
    if (index < furthest) return
    setFurthest(index + 1)
    lessonsApi.place(lesson.id, index + 1).catch(() => {}) // only where to pick it up; the lesson goes on
  }

  const restart = () => {
    setMissed([])
    opened.current = Date.now()
    setResumed(false)
    setFinished(false)
    go(0)
    attempts.current = {}
    setAttempt(fresh(lesson.steps[0].text, lesson.steps[0].hint))
    setFurthest(0)
    lessonsApi.place(lesson.id, 0).catch(() => {})
  }

  return {
    step, index, furthest, attempt, finished, error, resumed, firstTry, goTo,
    previous: index > 0 && !finished ? () => goTo(index - 1) : null,
    tap, choose, move, retry, showMe, next, restart, hint: () => change({ hinted: true }),
  }
}
