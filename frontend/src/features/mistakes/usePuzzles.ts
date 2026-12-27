import type { Chess } from 'chess.js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type Classification, type MoveGrade, type Puzzle, type PuzzleSummary } from '../../api'
import { gameFrom, moveLabel, squaresOf } from '../../board/game'
import type { Walk } from '../../board/walk'

/**
 * thinking: waiting for the student's move
 * grading:  their move is being checked
 * right:    found it
 * wrong:    not it: they can try again or see the solution
 * close:    a good move, but not the one: the same, except that it doesn't count as a miss
 * shown:    the solution is on the board
 * error:    the engine couldn't be reached
 */
export type PuzzleStatus = 'thinking' | 'grading' | 'right' | 'wrong' | 'close' | 'shown' | 'error'

/** What the board shows for a puzzle while it's being solved. */
export interface PuzzleBoard {
  game: Chess
  interactive: boolean
  lastMove: { from: string; to: string } | null
  solution: { from: string; to: string } | null
  /** The piece a hint points at. */
  highlight: string | null
  badge: { square: string; classification: Classification } | null
}

/** 1: the idea, 2: the piece, 3: the move. 0: none yet. */
export type HintLevel = 0 | 1 | 2 | 3
export interface PuzzleHint {
  level: HintLevel
  text: string
  /** The next one is being worked out. */
  loading: boolean
}
const NO_HINT: PuzzleHint = { level: 0, text: '', loading: false }

const PIECES: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }

const reason = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** The piece or the move of the puzzle's own solution, in words. */
function pointAt(puzzle: Puzzle, level: 2 | 3): string {
  if (level === 3) return `The engine's move is ${moveLabel(puzzle.moves.length, puzzle.best_san, puzzle.fen)}.`
  const { from } = squaresOf(puzzle.best)
  const piece = gameFrom(puzzle.moves, puzzle.fen).get(from as Parameters<Chess['get']>[0])
  return `Look at your ${piece ? PIECES[piece.type] : 'piece'} on ${from}.`
}

/**
 * "Learn from your mistakes": puzzles from the student's own games, with spaced repetition. Only the first
 * answer to a puzzle counts for its schedule: found at the first try, it comes back later than last time;
 * a wrong first try, or being shown the move, brings it back tomorrow. Once it's over the student can choose to play
 * on from it (startPlayOn): `playOn` is then the game so far (from the puzzle's `fen`, if it has one), for the opponent
 * to play on from.
 */
export function usePuzzles() {
  const [summary, setSummary] = useState<PuzzleSummary | null>(null)
  const [list, setList] = useState<Puzzle[] | null>(null)
  const [listError, setListError] = useState<string | null>(null)
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [status, setStatus] = useState<PuzzleStatus>('thinking')
  const [tried, setTried] = useState<string | null>(null)
  const [attempt, setAttempt] = useState<MoveGrade | null>(null)
  const [hint, setHint] = useState<PuzzleHint>(NO_HINT)
  // The puzzle as rescheduled once its result is recorded (null until then).
  const [scheduled, setScheduled] = useState<Puzzle | null>(null)
  const [playOn, setPlayOn] = useState<string[] | null>(null)
  const [loading, setLoading] = useState(false)
  // Why the puzzle that was asked for couldn't be had.
  const [failed, setFailed] = useState<string | null>(null)
  // Why the engine's move is the one, for the puzzle with this id (null: it couldn't be had).
  const [why, setWhy] = useState<{ id: string; walk: Walk | null } | null>(null)
  const explaining = useRef<AbortController | null>(null)
  const recorded = useRef(false)
  // When the puzzle came up, for how long it took.
  const shownAt = useRef(0)
  const pending = useRef<AbortController | null>(null)
  const hinting = useRef<AbortController | null>(null)
  // Counts what's been asked for, so that a puzzle that arrives after the student has moved on isn't put up.
  const asked = useRef(0)
  // Which puzzle is up, known at once: the address can change before a new `puzzle` has been rendered.
  const up = useRef<string | null>(null)

  const refresh = useCallback(() => {
    api.puzzles.summary().then(setSummary, () => {})
    api.puzzles.all().then(
      (all) => {
        setList(all)
        setListError(null)
      },
      (e) => setListError(reason(e)),
    )
  }, [])
  useEffect(refresh, [refresh])
  const retryList = () => {
    setListError(null)
    refresh()
  }

  const show = (next: Puzzle | null) => {
    pending.current?.abort()
    hinting.current?.abort()
    recorded.current = false
    shownAt.current = Date.now()
    up.current = next?.id ?? null
    setPuzzle(next)
    setStatus('thinking')
    setTried(null)
    setAttempt(null)
    setHint(NO_HINT)
    setScheduled(null)
    setPlayOn(null)
    // The engine needs a few seconds to say why its move is the one, so it's asked now, to be ready at the end. If it
    // couldn't last time, it's asked again.
    explaining.current?.abort()
    explaining.current = null
    if (next && !(why?.id === next.id && why.walk)) {
      const controller = (explaining.current = new AbortController())
      const { id } = next
      setWhy(null)
      api.puzzles.why(id, controller.signal).then(
        (walk) => {
          if (!controller.signal.aborted) setWhy({ id, walk })
        },
        () => {
          if (!controller.signal.aborted) setWhy({ id, walk: null })
        },
      )
    }
  }

  /** Put up the puzzle `get` comes back with. Returns it (null: there is none), or undefined if it couldn't be had or
   * the student has gone elsewhere meanwhile. */
  const fetching = async (get: () => Promise<Puzzle | null>): Promise<Puzzle | null | undefined> => {
    const turn = ++asked.current
    setLoading(true)
    setFailed(null)
    let found: Puzzle | null | undefined
    try {
      const got = await get()
      if (turn === asked.current) show((found = got))
    } catch (e) {
      if (turn === asked.current) setFailed(reason(e))
    }
    if (turn === asked.current) {
      setLoading(false)
      refresh()
    }
    return found
  }

  /** The puzzle due longest ago, or none if none is due. */
  const next = () => fetching(() => api.puzzles.next(false))
  /** A puzzle by its id, due or not. */
  const open = (id: string) => {
    show(null)
    return fetching(() => api.puzzles.get(id))
  }
  const isOpen = (id: string) => up.current === id
  /** Back to the list. */
  const close = () => {
    asked.current++
    setLoading(false)
    setFailed(null)
    show(null)
    refresh()
  }

  const record = (solved: boolean) => {
    if (!puzzle || recorded.current) return
    recorded.current = true
    const { id } = puzzle
    const seconds = Math.min(3600, Math.round((Date.now() - shownAt.current) / 1000))
    const turn = asked.current
    // Sent again a few times if it doesn't get through: a result that's lost puts the puzzle's schedule out.
    const send = (triesLeft: number) =>
      api.puzzles.result(id, solved, seconds).then(
        (p) => {
          if (turn === asked.current) setScheduled((was) => was ?? p)
          refresh()
        },
        () => {
          if (triesLeft > 0) window.setTimeout(() => send(triesLeft - 1), 3000)
        },
      )
    void send(3)
  }

  const play = async (uci: string) => {
    if (!puzzle || status !== 'thinking') return
    // A hint that's still on its way is about a move they've now made.
    hinting.current?.abort()
    setHint((h) => ({ ...h, loading: false }))
    const controller = new AbortController()
    pending.current = controller
    setTried(uci)
    setStatus('grading')
    try {
      const result = await api.puzzles.attempt(puzzle.id, uci, controller.signal)
      if (controller.signal.aborted) return
      setAttempt(result.grade)
      setStatus(result.correct ? 'right' : result.close ? 'close' : 'wrong')
      if (!result.close) record(result.correct)
    } catch {
      if (!controller.signal.aborted) {
        setTried(null)
        setStatus('error')
      }
    }
  }

  const finished = status === 'right' || status === 'shown'

  /** Back to the puzzle: after a miss, or to do it once more when it's over. Its result stays as it was. */
  const canTryAgain = finished || status === 'wrong' || status === 'close' || status === 'error'
  const tryAgain = () => {
    if (!canTryAgain) return
    if (finished) setHint(NO_HINT)
    setTried(null)
    setAttempt(null)
    setPlayOn(null)
    setStatus('thinking')
  }

  const canShow = status === 'thinking' || status === 'wrong' || status === 'close'
  const showSolution = () => {
    if (!canShow) return
    hinting.current?.abort()
    setHint(NO_HINT)
    setTried(null)
    setAttempt(null)
    setStatus('shown')
    record(false)
  }

  /** The next step of the hint: the idea, the piece, then the move, which counts as being shown the solution. */
  const canHint = status === 'thinking' && hint.level < 3 && !hint.loading
  const giveHint = async () => {
    if (!puzzle || !canHint) return
    const level = (hint.level + 1) as 1 | 2 | 3
    const controller = (hinting.current = new AbortController())
    setHint((h) => ({ ...h, loading: true }))
    let text: string | null = null
    try {
      const found = await api.hint({ moves: puzzle.moves, student_color: puzzle.color, level, fen: puzzle.fen }, controller.signal)
      // Looking again, the engine may like another move just as much. The hints lead to the puzzle's own solution.
      const same = level === 1 || (level === 2 ? found.square === squaresOf(puzzle.best).from : found.move === puzzle.best)
      if (same) text = found.text
    } catch {
      // The piece and the move are known without the engine; the idea isn't.
    }
    if (controller.signal.aborted) return
    if (text === null && level === 1) {
      setHint({ level: 0, text: "I couldn't come up with a hint just now.", loading: false })
      return
    }
    if (level === 3) record(false)
    setHint({ level, text: text ?? pointAt(puzzle, level as 2 | 3), loading: false })
  }

  // The game as it stands after the move that solved it, or after the solution.
  const solvedWith = status === 'right' ? tried : status === 'shown' ? (puzzle?.best ?? null) : null
  const over = useMemo(
    () => puzzle !== null && solvedWith !== null && gameFrom([...puzzle.moves, solvedWith], puzzle.fen).isGameOver(),
    [puzzle, solvedWith],
  )
  const canPlayOn = solvedWith !== null && !over && playOn === null
  /** Once it's over, the opponent plays on from your move, or from the solution. */
  const startPlayOn = () => {
    if (puzzle && canPlayOn) setPlayOn([...puzzle.moves, solvedWith])
  }
  /** Back to the finished puzzle. */
  const stopPlayOn = () => setPlayOn(null)

  /** Remove the puzzle for good. Throws if that didn't work. */
  const remove = async () => {
    if (puzzle) await api.puzzles.remove(puzzle.id)
    refresh()
  }

  const board = useMemo((): PuzzleBoard | null => {
    if (!puzzle) return null
    const moves = [...puzzle.moves, ...(tried ? [tried] : [])]
    const last = moves.at(-1)
    const hinted = status === 'thinking' ? hint.level : 0
    return {
      game: gameFrom(moves, puzzle.fen),
      interactive: status === 'thinking',
      lastMove: last ? squaresOf(last) : null,
      solution: status === 'shown' || hinted === 3 ? squaresOf(puzzle.best) : null,
      highlight: hinted === 2 ? squaresOf(puzzle.best).from : null,
      badge: attempt ? { square: attempt.uci.slice(2, 4), classification: attempt.classification } : null,
    }
  }, [puzzle, tried, attempt, status, hint.level])

  return {
    summary, list, listError, puzzle, status, finished, tried, attempt, hint, scheduled, playOn, loading, failed, board,
    /** undefined: the engine is still on it. */
    why: puzzle && why?.id === puzzle.id ? why.walk : undefined,
    canPlayOn, canHint, canShow, canTryAgain,
    refresh, retryList, next, open, isOpen, close, play, tryAgain, showSolution, giveHint, startPlayOn, stopPlayOn, remove,
  }
}
