import { useEffect, useRef, useState } from 'react'
import type { MoveGrade } from '../../api'
import { gameFrom, toMove } from '../../board/game'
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
  /** The moves whose first try was wrong, or that they asked to be shown: each counts once, however many tries. */
  missed: number[]
  /** The move to play is drawn on the board: always, while learning. */
  shown: boolean
  /** The last wrong try, with the engine's grade of it once that comes back. */
  wrong: { uci: string; san: string; grade: MoveGrade | null } | null
  /** The student's last right move, and whether it took more than one try. */
  right: { at: number; helped: boolean } | null
}

const REPLY_MS = 480 // long enough to see what the opponent did
const KNOWN_MS = 190

const miss = (s: RunState) => (s.missed.includes(s.at) ? s.missed : [...s.missed, s.at])

/** A run through one line of a course: learning it with its moves shown, or playing it from memory. */
export function useRun(course: api.Course, line: api.CourseLine, mode: Mode, onRecorded: () => Promise<void>) {
  // While a line is new, and when it's first played from memory, the moves the student knows from other lines are
  // played for them, up to where this one goes its own way. Later reviews are the whole line.
  const [skip] = useState(() => (line.progress && (mode === 'learn' || line.progress.reviews > 0) ? 0 : known(course, line)))
  const [state, setState] = useState<RunState>(() => ({
    at: 0, status: 'playing', missed: [], shown: false, wrong: null, right: null,
    ...(mode === 'learn' && !course.lines.some((l) => l.chapter === line.chapter && l.progress) && { status: 'intro' as const }),
  }))
  const [recorded, setRecorded] = useState<api.Recorded | null>(null)
  const [unsaved, setUnsaved] = useState<string | null>(null)
  const started = useRef(performance.now())
  const seconds = useRef(0)
  const { at, status } = state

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
    try {
      const saved = mode === 'learn'
        ? await api.learn(course.id, line.id, seconds.current)
        : await api.review(course.id, line.id, state.missed.length, seconds.current)
      await onRecorded()
      setRecorded(saved)
    } catch (e) {
      setUnsaved((e as Error).message)
    }
  }
  const finished = useRef(false)
  useEffect(() => {
    if (status !== 'done' || finished.current) return
    finished.current = true
    seconds.current = Math.round((performance.now() - started.current) / 100) / 10
    void record()
  }, [status])

  const begin = () => {
    started.current = performance.now()
    setState((s) => ({ ...s, status: 'playing' }))
  }

  const move = (uci: string) => {
    if (status !== 'thinking' && status !== 'wrong') return
    if (uci === line.moves[at]) {
      setState((s) => ({ ...s, at: at + 1, status: 'playing', right: { at, helped: s.missed.includes(at) }, wrong: null, shown: false }))
      return
    }
    const before = line.moves.slice(0, at)
    const san = gameFrom(before).move(toMove(uci)).san
    // While learning, a wrong move is only a slip. From memory it's one to go over.
    setState((s) => ({ ...s, status: 'wrong', wrong: { uci, san, grade: null }, missed: mode === 'learn' ? s.missed : miss(s) }))
    if (mode === 'learn') return
    // What the engine makes of it, so it's clear whether it was bad or just not the course's choice.
    api.grade([...before, uci]).then(
      (grade) => setState((s) => (s.at === at && s.wrong?.uci === uci ? { ...s, wrong: { ...s.wrong, grade } } : s)),
      () => {},
    )
  }

  /** Draw the move. It wasn't remembered, so it's one to go over. */
  const show = () => setState((s) => ({ ...s, status: 'thinking', wrong: null, shown: true, missed: miss(s) }))

  return { ...state, skip, recorded, unsaved, record, begin, move, show }
}
