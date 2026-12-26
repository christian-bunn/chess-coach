import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Course, type CourseInfo, type CourseLine, type Eval, type LineProgress, type MoveGrade } from '../../api'
import { gameFrom } from '../../board/game'

export type DrillMode = 'learn' | 'review'

/**
 * opponent: the opponent's move from the line is about to be played
 * thinking: the student's move
 * wrong:    the student played something other than the repertoire move (they try again)
 * done:     the line is complete
 */
export type DrillStatus = 'opponent' | 'thinking' | 'wrong' | 'done'

/** A run through one line of a course: learning it with the moves shown, or playing it from memory. */
export interface Drill {
  line: CourseLine
  mode: DrillMode
  /** How many of the line's moves are on the board. */
  at: number
  status: DrillStatus
  /** Positions where the student's first try was wrong, or they asked to be shown the move. */
  mistakes: number
  /** Whether this position has already counted as a mistake (it counts once, however many tries it takes). */
  missedHere: boolean
  /** The repertoire move is drawn on the board (always, while learning). */
  shown: boolean
  /** The student's last wrong try, with the engine's grade of it once that comes back. */
  wrong: { san: string; grade: MoveGrade | null } | null
  /** Once a run from memory is recorded: the line as rescheduled, and whether the run counted (it was due). */
  result: { line: LineProgress; counted: boolean } | null
  /** The engine's view of the position where the line ends. */
  finalEval: Eval | null
}

/** What the board shows in a course. */
export interface CourseBoard {
  game: Chess
  interactive: boolean
  userColor: 'w' | 'b'
  orientation: 'white' | 'black'
  lastMove: { from: string; to: string } | null
  /** The repertoire move: while learning, or when the student asks to be shown it. */
  arrow: { from: string; to: string } | null
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export const isDue = (line: CourseLine) => line.progress !== null && new Date(line.progress.due).getTime() <= Date.now()

/** Courses: a repertoire learned line by line, each line coming back for review on its own schedule. */
export function useCourses() {
  const [list, setList] = useState<CourseInfo[] | null>(null)
  const [course, setCourse] = useState<Course | null>(null)
  const [drill, setDrill] = useState<Drill | null>(null)
  // Bumped when a run starts or stops, so a stopped run's late moves and replies are dropped.
  const run = useRef(0)

  const refresh = () => {
    api.courses.list().then((found) => {
      setList(found)
      // With only one course there's nothing to choose: open it.
      if (found.length === 1 && !course) void open(found[0].id)
    }, () => setList([]))
    if (course) void reload(course.id)
  }
  useEffect(refresh, [])

  const reload = async (id: string) => {
    const fresh = await api.courses.get(id).catch(() => null)
    if (fresh) setCourse(fresh)
    return fresh
  }

  const open = async (id: string) => {
    run.current++
    setDrill(null)
    await reload(id)
  }

  const close = () => {
    run.current++
    setDrill(null)
    setCourse(null)
    api.courses.list().then(setList, () => {})
  }

  const studentChar = course?.side === 'black' ? 'b' : 'w'
  const studentsTurn = (at: number) => (at % 2 === 0) === (course?.side !== 'black')

  /** Play the opponent's moves until it's the student's turn or the line ends. */
  const advance = async (id: number, from: Drill) => {
    let d = from
    while (d.at < d.line.moves.length && !studentsTurn(d.at)) {
      setDrill({ ...d, status: 'opponent' })
      await wait(d.at === 0 ? 300 : 550)
      if (id !== run.current) return
      d = { ...d, at: d.at + 1 }
    }
    if (d.at < d.line.moves.length) {
      setDrill({ ...d, status: 'thinking', shown: d.mode === 'learn', missedHere: false, wrong: null })
      return
    }
    setDrill({ ...d, status: 'done', wrong: null, shown: false })
    void finish(id, d)
  }

  /** A completed run: learning marks the line learned; a run from memory is a review (if the line was due). */
  const finish = async (id: number, d: Drill) => {
    if (!course) return
    api.analyze(d.line.moves).then(
      (a) => id === run.current && setDrill((cur) => cur && { ...cur, finalEval: a.eval }),
      () => {},
    )
    if (d.mode === 'learn') await api.courses.learn(course.id, d.line.id).catch(() => null)
    else {
      const result = await api.courses.review(course.id, d.line.id, d.mistakes).catch(() => null)
      if (result && id === run.current) setDrill((cur) => cur && { ...cur, result: { line: result.line, counted: result.counted } })
    }
    await reload(course.id)
  }

  /** Run a line: learning it (the moves are shown) or from memory. */
  const start = (line: CourseLine, mode: DrillMode) => {
    const id = ++run.current
    const d: Drill = {
      line, mode, at: 0, status: 'opponent', mistakes: 0, missedHere: false, shown: false, wrong: null, result: null,
      finalEval: null,
    }
    setDrill(d)
    void advance(id, d)
  }

  /** A new line is learned; one already learned is played from memory. */
  const startLine = (line: CourseLine) => start(line, line.progress ? 'review' : 'learn')

  const dueLines = useMemo(() => {
    if (!course) return []
    return course.lines
      .filter(isDue)
      .sort((a, b) => new Date(a.progress!.due).getTime() - new Date(b.progress!.due).getTime())
  }, [course])
  const newLines = useMemo(() => course?.lines.filter((l) => !l.progress) ?? [], [course])

  /** The next line to review (most overdue first), leaving out the one just run. */
  const nextDue = () => dueLines.find((l) => l.id !== drill?.line.id) ?? null
  /** The next new line, in the course's order. */
  const nextNew = () => newLines.find((l) => l.id !== drill?.line.id) ?? null

  const move = (uci: string) => {
    const d = drill
    if (!d || (d.status !== 'thinking' && d.status !== 'wrong')) return
    if (uci === d.line.moves[d.at]) {
      void advance(run.current, { ...d, at: d.at + 1, wrong: null, shown: false })
      return
    }
    const before = d.line.moves.slice(0, d.at)
    const san = gameFrom(before).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san
    // While learning, a wrong move is just a slip: the arrow shows the move. From memory, it's a mistake.
    const counts = d.mode === 'review' && !d.missedHere
    setDrill({ ...d, status: 'wrong', wrong: { san, grade: null }, mistakes: d.mistakes + (counts ? 1 : 0), missedHere: d.missedHere || counts })
    if (d.mode === 'review') {
      // What the engine makes of the move, so it's clear whether it was bad or just not the repertoire's choice.
      const id = run.current
      const at = d.at
      api.grade([...before, uci]).then(
        (grade) =>
          id === run.current &&
          setDrill((cur) => (cur && cur.at === at && cur.wrong?.san === san ? { ...cur, wrong: { san, grade } } : cur)),
        () => {},
      )
    }
  }

  // Being shown the move counts as a mistake (unless a wrong try here already did): it wasn't recalled.
  const showAnswer = () =>
    setDrill((d) => d && { ...d, shown: true, mistakes: d.missedHere ? d.mistakes : d.mistakes + 1, missedHere: true })

  const stop = () => {
    run.current++
    setDrill(null)
  }

  /** Put a line back to new. */
  const forget = async (line: CourseLine) => {
    if (!course) return
    await api.courses.forget(course.id, line.id).catch(() => null)
    await reload(course.id)
  }

  const board = useMemo((): CourseBoard | null => {
    if (!course) return null
    const orientation = course.side
    if (!drill) return { game: new Chess(), interactive: false, userColor: studentChar, orientation, lastMove: null, arrow: null }
    const played = drill.line.moves.slice(0, drill.at)
    const last = played.at(-1)
    const next = drill.line.moves[drill.at]
    const yourTurn = drill.status === 'thinking' || drill.status === 'wrong'
    return {
      game: gameFrom(played),
      interactive: yourTurn,
      userColor: studentChar,
      orientation,
      lastMove: last ? { from: last.slice(0, 2), to: last.slice(2, 4) } : null,
      arrow: yourTurn && drill.shown && next ? { from: next.slice(0, 2), to: next.slice(2, 4) } : null,
    }
  }, [course, drill, studentChar])

  return {
    list, course, open, close, refresh,
    drill, start, startLine, move, showAnswer, stop, forget,
    dueLines, newLines, nextDue, nextNew,
    board,
  }
}
