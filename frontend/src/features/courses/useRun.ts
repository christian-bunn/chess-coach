import { useEffect, useRef, useState } from 'react'
import type { MoveGrade } from '../../api'
import { gameFrom, toMove } from '../../board/game'
import { GOOD_GRADES } from '../../board/grades'
import * as api from './api'
import { isMine, known, type Mode } from './lines'

/**
 * intro:    the chapter's introduction is up, before its first line
 * playing:  moves are being played for the student: the opponent's, or ones they know from other lines
 * thinking: the student's move
 * wrong:    they tried something else, and try again
 * done:     the line is complete
 */
export type Status = 'intro' | 'playing' | 'thinking' | 'wrong' | 'done'

export interface RunState {
  /** How many of the line's moves are on the board. */
  at: number
  status: Status
  /** What counts against the student at each move: the wrong moves they tried, a hint, being shown it. A try the
   * engine turns out to like is taken off again. */
  against: Record<number, string[]>
  /** Tries the engine hasn't graded yet. */
  grading: number
  /** The piece to move is picked out on the board. */
  hinted: boolean
  /** The move to play is drawn on the board: always, while learning. */
  shown: boolean
  /** The last wrong try, with the engine's grade of it once that comes back. */
  wrong: { uci: string; san: string; grade: MoveGrade | null } | null
  /** The student's last right move, and whether it took more than one try. */
  right: { at: number; helped: boolean } | null
}

const REPLY_MS = 480 // long enough to see what the opponent did
const KNOWN_MS = 190

const HINT = 'hint'
const SHOWN = 'shown'

const miss = (s: RunState, how: string) =>
  s.against[s.at]?.includes(how) ? s.against : { ...s.against, [s.at]: [...(s.against[s.at] ?? []), how] }

/** The moves to go over: each counts once, however many tries it took. */
const missedIn = (against: RunState['against']) => Object.keys(against).map(Number).filter((i) => against[i].length > 0)

/** What a reload or a look at another page would lose. */
interface Kept {
  at: number
  against: RunState['against']
  /** Set once the run is finished and saved. */
  recorded: api.Recorded | null
}

const storage = (course: string, line: string, mode: Mode) => `chess-coach.courses.${course}.${line}.${mode}`

function recall(course: api.Course, line: api.CourseLine, mode: Mode): Kept | null {
  try {
    const kept = JSON.parse(sessionStorage.getItem(storage(course.id, line.id, mode)) ?? 'null') as Kept | null
    return kept && kept.at <= line.moves.length ? kept : null
  } catch {
    return null
  }
}

function remember(course: string, line: string, mode: Mode, kept: Kept | null) {
  try {
    if (kept) sessionStorage.setItem(storage(course, line, mode), JSON.stringify(kept))
    else sessionStorage.removeItem(storage(course, line, mode))
  } catch {
    // Then a reload starts the line over; nothing recorded is lost.
  }
}

/** Start a line over the next time it's opened, rather than where it was left. */
export function forgetRun(course: string, line: string) {
  remember(course, line, 'learn', null)
  remember(course, line, 'review', null)
}

/** A run through one line of a course: learning it with its moves shown, or playing it from memory. One left half way
 * carries on from there, mistakes and all. One that's finished starts over, unless the student is `returning` to it. */
export function useRun(
  course: api.Course, line: api.CourseLine, mode: Mode, returning: boolean, onRecorded: (progress: api.LineProgress) => void,
) {
  const [kept] = useState(() => {
    const found = recall(course, line, mode)
    return found?.recorded && !returning ? null : found
  })
  // While a line is new, and when it's first played from memory, the moves the student knows from other lines are
  // played for them, up to where this one goes its own way. Later reviews are the whole line.
  const [skip] = useState(() => (line.progress && (mode === 'learn' || line.progress.reviews > 0) ? 0 : known(course, line)))
  const [state, setState] = useState<RunState>(() => ({
    at: kept?.at ?? 0, status: kept?.recorded ? 'done' : 'playing', against: kept?.against ?? {}, grading: 0, hinted: false,
    shown: false, wrong: null, right: null,
    ...(!kept && mode === 'learn' && !course.lines.some((l) => l.chapter === line.chapter && l.progress) && { status: 'intro' as const }),
  }))
  const [recorded, setRecorded] = useState<api.Recorded | null>(kept?.recorded ?? null)
  const [unsaved, setUnsaved] = useState<string | null>(null)
  const started = useRef(performance.now())
  const seconds = useRef(0)
  const { at, status, against, grading } = state
  const missed = missedIn(against)

  useEffect(() => {
    remember(course.id, line.id, mode, at > 0 || missed.length > 0 ? { at, against, recorded } : null)
  }, [at, against, recorded])

  useEffect(() => {
    if (status !== 'playing') return
    // The student's turn already: the line starts with their move, or they've just been shown what they know.
    const waits = (n: number) => n >= skip && isMine(course, n)
    const next = (n: number): Partial<RunState> =>
      n === line.moves.length
        ? { status: 'done' }
        : waits(n)
          ? { status: 'thinking', shown: mode === 'learn', wrong: null }
          : { status: 'playing' }
    if (at === line.moves.length || waits(at)) {
      setState((s) => ({ ...s, ...next(at) }))
      return
    }
    const timer = setTimeout(() => setState((s) => ({ ...s, at: at + 1, ...next(at + 1) })), at < skip ? KNOWN_MS : REPLY_MS)
    return () => clearTimeout(timer)
  }, [status, at])

  const record = async () => {
    setUnsaved(null)
    let saved: api.Recorded
    try {
      saved = mode === 'learn'
        ? await api.learn(course.id, line.id, seconds.current)
        : await api.review(course.id, line.id, missed.length, seconds.current)
    } catch (e) {
      setUnsaved((e as Error).message)
      return
    }
    // It's saved, whatever becomes of the page's own copy: saving it again would count it twice.
    setRecorded(saved)
    onRecorded(saved.line)
  }
  const finished = useRef(recorded !== null)
  useEffect(() => {
    if (status !== 'done' || finished.current) return
    if (!seconds.current) seconds.current = Math.round((performance.now() - started.current) / 100) / 10
    if (grading > 0) return // a try still being graded may not count against them
    finished.current = true
    void record()
  }, [status, grading])

  const begin = () => {
    started.current = performance.now()
    setState((s) => ({ ...s, status: 'playing' }))
  }

  const move = (uci: string) => {
    if (status !== 'thinking' && status !== 'wrong') return
    if (uci === line.moves[at]) {
      setState((s) => ({ ...s, at: at + 1, status: 'playing', right: { at, helped: missedIn(s.against).includes(at) }, wrong: null, shown: false, hinted: false }))
      return
    }
    const before = line.moves.slice(0, at)
    const san = gameFrom(before).move(toMove(uci)).san
    // While learning, a wrong move is only a slip. From memory it's one to go over.
    setState((s) => ({
      ...s, status: 'wrong', wrong: { uci, san, grade: null },
      ...(mode === 'review' && { against: miss(s, uci), grading: s.grading + 1 }),
    }))
    if (mode === 'learn') return
    // What the engine makes of it, so it's clear whether it was bad or just not the course's choice. A good move isn't
    // a slip of memory worth going back over, so it doesn't count.
    api.grade([...before, uci]).then(
      (grade) => setState((s) => ({
        ...s, grading: s.grading - 1,
        wrong: s.at === at && s.wrong?.uci === uci ? { ...s.wrong, grade } : s.wrong,
        against: GOOD_GRADES.has(grade.classification)
          ? { ...s.against, [at]: (s.against[at] ?? []).filter((how) => how !== uci) }
          : s.against,
      })),
      () => setState((s) => ({ ...s, grading: s.grading - 1 })),
    )
  }

  /** Point at the piece, then, asked again, draw the move. Either way it wasn't remembered, so it's one to go over. */
  const help = () => setState((s) => ({
    ...s, status: 'thinking', wrong: null, hinted: true, shown: s.hinted, against: miss(s, s.hinted ? SHOWN : HINT),
  }))

  return { ...state, missed, skip, recorded, unsaved, record, begin, move, help }
}
