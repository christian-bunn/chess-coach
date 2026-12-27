import { useCallback, useEffect, useRef, useState } from 'react'
import { play } from '../../board/sounds'
import { visionApi, type DrillKind, type RunResult, type VisionDrill, type VisionQuestion } from './api'

const BATCH = 40
/** Fetch more when this few are left. */
const RUNNING_LOW = 12
/** Answered with one thing, so there's nothing more to find in it. */
const quick = (kind: DrillKind) => kind === 'square' || kind === 'name' || kind === 'choice'

/** How long a finished question stays up before the next. */
const ON_AFTER = { square: 130, name: 130, choice: 130, route: 320, squares: 380, moves: 380 }
/** The quick drills go on by themselves after a mistake too. */
const LOOK_FOR = 1500

export type RunPhase = 'ready' | 'running' | 'right' | 'wrong' | 'over'

/** What's been answered of the question in front of the student. */
interface Answered {
  found: string[]
  bad: string | null
  message: string
}
const NOTHING: Answered = { found: [], bad: null, message: '' }

/** In a run without a clock, the most time one question counts for (seconds): a page left open isn't practice. */
const LONGEST_LOOK = 120
/** The most the server takes for one run. */
const LONGEST_RUN = 3600

/** A run of a drill: timed, or a number of questions with no clock. Questions come in batches with their answers, so
 * there's never a wait, and the clock stops while the student looks at what went wrong. In a run without a clock nothing
 * goes on by itself: every answer, right or wrong, stays up until the student moves on. */
export function useRun(drill: VisionDrill, level: number) {
  const [phase, setPhase] = useState<RunPhase>('ready')
  const [questions, setQuestions] = useState<VisionQuestion[]>([])
  const [at, setAt] = useState(0)
  const [answered, setAnswered] = useState(NOTHING)
  const [right, setRight] = useState(0)
  const [wrong, setWrong] = useState(0)
  const [streak, setStreak] = useState(0)
  const [left, setLeft] = useState(drill.seconds)
  const [result, setResult] = useState<RunResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  /** Why the score isn't saved. */
  const [unsaved, setUnsaved] = useState<string | null>(null)
  /** How many scores have been saved. */
  const [saves, setSaves] = useState(0)
  /** The run being shown: a score that's saved after another has begun has nothing to show. */
  const current = useRef<object | null>(null)
  const saving = useRef(false)
  const timer = useRef(0)
  const asking = useRef<object | null>(null)
  const question: VisionQuestion | undefined = questions[at]
  /** How many questions a run without a clock has. */
  const length = drill.questions
  /** The time spent on a run without a clock, and how much of it on the question that's up (seconds). */
  const spent = useRef({ all: 0, here: 0 })

  const fetchMore = useCallback((fresh: boolean) => {
    if (asking.current) return
    const ask = {}
    asking.current = ask
    visionApi.questions(drill.id, level, BATCH).then(
      (more) => {
        if (asking.current !== ask) return // for another level
        setQuestions((q) => (fresh ? more : [...q, ...more]))
        setError(null)
      },
      (e: Error) => {
        if (asking.current === ask) setError(e.message)
      },
    ).finally(() => {
      if (asking.current === ask) asking.current = null
    })
  }, [drill.id, level])

  // The first batch is there before the student presses Start.
  useEffect(() => {
    let wanted = true
    asking.current = null
    window.clearTimeout(timer.current)
    setPhase('ready')
    setResult(null)
    setQuestions([])
    setAt(0)
    setLeft(drill.seconds)
    visionApi.questions(drill.id, level, BATCH).then((q) => {
      if (!wanted) return
      setQuestions(q)
      setError(null)
    }, (e: Error) => wanted && setError(e.message))
    return () => {
      wanted = false
      window.clearTimeout(timer.current)
    }
  }, [drill.id, level, drill.seconds])

  const low = phase !== 'ready' && phase !== 'over' && questions.length - at < RUNNING_LOW
  useEffect(() => {
    if (low) fetchMore(false)
  }, [low, at, fetchMore])

  // The clock. It stands still while a mistake is being looked at, and when the page is out of sight
  // or the next question isn't here yet.
  const ticking = length === null && (phase === 'running' || phase === 'right') && question !== undefined
  useEffect(() => {
    if (!ticking) return
    let before = performance.now()
    const tick = window.setInterval(() => {
      const now = performance.now()
      const passed = document.hidden ? 0 : (now - before) / 1000
      before = now
      setLeft((l) => Math.max(0, l - passed))
    }, 100)
    return () => window.clearInterval(tick)
  }, [ticking])

  // Without a clock the time is still kept, for the activity log.
  const counting = length !== null && (phase === 'running' || phase === 'right' || phase === 'wrong') && question !== undefined
  useEffect(() => {
    if (!counting) return
    let before = performance.now()
    const tick = window.setInterval(() => {
      const now = performance.now()
      const passed = document.hidden ? 0 : Math.min((now - before) / 1000, LONGEST_LOOK - spent.current.here)
      before = now
      spent.current.here += passed
      spent.current.all += passed
    }, 500)
    return () => window.clearInterval(tick)
  }, [counting])

  const save = () => {
    const run = current.current
    if (saving.current || !run) return
    saving.current = true
    setUnsaved(null)
    const seconds = length === null ? drill.seconds : Math.min(LONGEST_RUN, Math.round(spent.current.all))
    visionApi.finish(drill.id, { level, right, wrong, seconds }).then(
      (saved) => {
        setSaves((n) => n + 1)
        if (current.current === run) setResult(saved)
      },
      (e: Error) => {
        if (current.current === run) setUnsaved(e.message)
      },
    ).finally(() => {
      if (current.current === run) saving.current = false
    })
  }
  useEffect(() => {
    if (left > 0 || !ticking) return
    finish()
  }, [left, ticking])
  const finish = () => {
    window.clearTimeout(timer.current)
    setPhase('over')
    play('end')
    save()
  }

  const start = () => {
    if (questions.length === 0) return
    window.clearTimeout(timer.current)
    // Never the same questions twice in a row.
    if (phase === 'over') setQuestions((q) => q.slice(at + 1))
    current.current = {}
    saving.current = false
    setUnsaved(null)
    setAt(0)
    setAnswered(NOTHING)
    setRight(0)
    setWrong(0)
    setStreak(0)
    setResult(null)
    setError(null)
    setLeft(drill.seconds)
    spent.current = { all: 0, here: 0 }
    setPhase('running')
    play('start')
  }

  /** Give the run up. Nothing is saved, and the next one has other questions. */
  const stop = () => {
    window.clearTimeout(timer.current)
    current.current = null
    if (questions.length <= at + 1) fetchMore(false)
    setQuestions((q) => q.slice(at + 1))
    setAt(0)
    setAnswered(NOTHING)
    setLeft(drill.seconds)
    setPhase('ready')
  }

  const next = () => {
    if (length !== null && at + 1 >= length) return finish()
    window.clearTimeout(timer.current)
    spent.current.here = 0
    setAt((i) => i + 1)
    setAnswered(NOTHING)
    setPhase('running')
  }

  const good = (found: string[]) => {
    if (!question) return
    setAnswered({ found, bad: null, message: '' })
    setRight((n) => n + 1)
    setStreak((n) => n + 1)
    setPhase('right')
    play('move')
    if (length === null) timer.current = window.setTimeout(next, ON_AFTER[question.kind])
  }
  const mistake = (found: string[], bad: string, message: string) => {
    if (!question) return
    setAnswered({ found, bad, message })
    setWrong((n) => n + 1)
    setStreak(0)
    setPhase('wrong')
    if (length === null && quick(question.kind)) timer.current = window.setTimeout(next, LOOK_FOR)
  }

  /** An answer, or part of one: a square, an option or a move. `message` says what's wrong with it, if it is. */
  const answer = (given: string, message: string) => {
    if (phase !== 'running' || !question || answered.found.includes(given)) return
    if (!question.answer.includes(given)) {
      mistake(answered.found, given, message)
      return
    }
    const found = [...answered.found, given]
    const all = quick(question.kind) || found.length === question.answer.length
    if (all) good(found)
    else {
      setAnswered({ found, bad: null, message: '' })
      play('move')
    }
  }

  /** A step of the knight's: any shortest route counts, so it's marked by how far there is still to go. */
  const hop = (square: string) => {
    if (phase !== 'running' || !question?.start || !question.target || question.moves === null) return
    const route = [question.start, ...answered.found]
    const here = route[route.length - 1]
    if (!isKnightMove(here, square)) return // not a jump; probably a slip of the finger
    const found = [...answered.found, square]
    if (question.avoid.includes(square)) {
      mistake(answered.found, square, `${square} is one of the squares to stay off.`)
    } else if (found.length + (distance(square, question.target, question.avoid) ?? Infinity) > question.moves) {
      const best = question.answer.join(' – ')
      mistake(found, square, `From ${square} it takes too long. It can be done in ${question.moves}: ${best}.`)
    } else if (square === question.target) good(found)
    else {
      setAnswered({ found, bad: null, message: '' })
      play('move')
    }
  }

  return {
    phase, question, at, answered, right, wrong, streak, left, result, error, unsaved, saves, save, score: Math.max(0, right - wrong),
    loading: questions.length === 0 && !error, start, stop, next, answer, hop, retry: () => fetchMore(phase === 'ready'),
  }
}

const file = (square: string) => square.charCodeAt(0) - 97
const rank = (square: string) => Number(square[1]) - 1

export function isKnightMove(from: string, to: string): boolean {
  const [x, y] = [Math.abs(file(from) - file(to)), Math.abs(rank(from) - rank(to))]
  return x * y === 2
}

/** The fewest knight moves between two squares, staying off `avoid`; null if there's no way. */
export function distance(from: string, to: string, avoid: string[]): number | null {
  const all = Array.from({ length: 64 }, (_, i) => `${'abcdefgh'[i % 8]}${Math.floor(i / 8) + 1}`)
  const seen = new Set([from, ...avoid])
  let edge = [from]
  for (let n = 0; edge.length > 0; n++) {
    if (edge.includes(to)) return n
    edge = all.filter((s) => !seen.has(s) && edge.some((e) => isKnightMove(e, s)))
    edge.forEach((s) => seen.add(s))
  }
  return null
}
