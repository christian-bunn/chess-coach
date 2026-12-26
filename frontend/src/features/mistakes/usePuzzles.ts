import { Chess } from 'chess.js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type Classification, type MoveGrade, type Puzzle, type PuzzleSummary } from '../../api'
import type { Walk } from '../../board/walk'

/**
 * thinking: waiting for the student's move
 * grading:  their move is being checked
 * right:    found it (the opponent then plays on)
 * wrong:    not it: they can try again or see the solution
 * shown:    the solution is on the board (playing a move plays on from there)
 * error:    the engine couldn't be reached
 */
export type PuzzleStatus = 'thinking' | 'grading' | 'right' | 'wrong' | 'shown' | 'error'

/** What the board shows for a puzzle while it's being solved. */
export interface PuzzleBoard {
  game: Chess
  interactive: boolean
  lastMove: { from: string; to: string } | null
  solution: { from: string; to: string } | null
  badge: { square: string; classification: Classification } | null
}

function gameFrom(moves: string[]): Chess {
  const game = new Chess()
  for (const uci of moves) game.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
  return game
}

/**
 * "Learn from your mistakes": puzzles from the student's own games, with spaced repetition. Only the first
 * answer to a puzzle counts for its schedule: found at the first try, it comes back later than last time;
 * a wrong first try, or asking for the solution, brings it back tomorrow. Once it's solved and the student chooses
 * to play on (startPlayOn), or plays a move after seeing the solution, `playOn` is the game so far, for the
 * opponent to play on from.
 */
export function usePuzzles() {
  const [summary, setSummary] = useState<PuzzleSummary | null>(null)
  const [list, setList] = useState<Puzzle[] | null>(null)
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [status, setStatus] = useState<PuzzleStatus>('thinking')
  const [tried, setTried] = useState<string | null>(null)
  const [attempt, setAttempt] = useState<MoveGrade | null>(null)
  // The puzzle as rescheduled once its result is recorded (null until then).
  const [scheduled, setScheduled] = useState<Puzzle | null>(null)
  const [playOn, setPlayOn] = useState<string[] | null>(null)
  const [loading, setLoading] = useState(false)
  // Why the engine's move is the one, for the puzzle with this id (null: it couldn't be had).
  const [why, setWhy] = useState<{ id: string; walk: Walk | null } | null>(null)
  const explaining = useRef<AbortController | null>(null)
  const recorded = useRef(false)
  // When the puzzle came up, for how long it took.
  const shownAt = useRef(0)
  const pending = useRef<AbortController | null>(null)

  const refresh = useCallback(() => {
    api.puzzles.summary().then(setSummary, () => {})
    api.puzzles.all().then(setList, () => {})
  }, [])
  useEffect(refresh, [refresh])

  const show = (next: Puzzle | null) => {
    pending.current?.abort()
    recorded.current = false
    shownAt.current = Date.now()
    setPuzzle(next)
    setStatus('thinking')
    setTried(null)
    setAttempt(null)
    setScheduled(null)
    setPlayOn(null)
    // The engine needs a few seconds to say why its move is the one, so it's asked now, to be ready at the end.
    explaining.current?.abort()
    explaining.current = null
    if (next && why?.id !== next.id) {
      const controller = (explaining.current = new AbortController())
      const { id } = next
      api.puzzles.why(id, controller.signal).then(
        (walk) => setWhy({ id, walk }),
        () => {
          if (!controller.signal.aborted) setWhy({ id, walk: null })
        },
      )
    }
  }

  const fetching = async (get: () => Promise<Puzzle | null>) => {
    setLoading(true)
    try {
      show(await get())
    } catch {
      show(null)
    } finally {
      setLoading(false)
      refresh()
    }
  }

  /** The puzzle due longest ago, or back to the list if none is due. */
  const next = () => fetching(() => api.puzzles.next(false))
  /** A puzzle picked from the list, due or not. */
  const open = (id: string) => fetching(() => api.puzzles.get(id))
  /** Back to the list. */
  const close = () => {
    show(null)
    refresh()
  }

  const record = (solved: boolean) => {
    if (!puzzle || recorded.current) return
    recorded.current = true
    const { id } = puzzle
    const seconds = Math.min(3600, Math.round((Date.now() - shownAt.current) / 1000))
    // Sent again a few times if it doesn't get through: a result that's lost puts the puzzle's schedule out.
    const send = (triesLeft: number) =>
      api.puzzles.result(id, solved, seconds).then(
        (p) => {
          setScheduled((was) => was ?? p)
          refresh()
        },
        () => {
          if (triesLeft > 0) window.setTimeout(() => send(triesLeft - 1), 3000)
        },
      )
    void send(3)
  }

  const play = async (uci: string) => {
    if (!puzzle) return
    if (status === 'shown') {
      // After seeing the solution, a move plays on from the puzzle position.
      setPlayOn([...puzzle.moves, uci])
      return
    }
    if (status !== 'thinking') return
    const controller = new AbortController()
    pending.current = controller
    setTried(uci)
    setStatus('grading')
    try {
      const result = await api.puzzles.attempt(puzzle.id, uci, controller.signal)
      if (controller.signal.aborted) return
      setAttempt(result.grade)
      setStatus(result.correct ? 'right' : 'wrong')
      record(result.correct)
    } catch {
      if (!controller.signal.aborted) {
        setTried(null)
        setStatus('error')
      }
    }
  }

  const tryAgain = () => {
    setTried(null)
    setAttempt(null)
    setStatus('thinking')
  }

  const showSolution = () => {
    pending.current?.abort()
    setTried(null)
    setAttempt(null)
    setStatus('shown')
    record(false)
  }

  /** Once it's solved, the opponent plays on from your move (it waits for this, so your move keeps its badge
   * until you're ready). */
  const startPlayOn = () => {
    if (puzzle && status === 'right' && tried) setPlayOn([...puzzle.moves, tried])
  }

  const remove = async () => {
    if (!puzzle) return
    await api.puzzles.remove(puzzle.id).catch(() => {})
    close()
  }

  const board = useMemo((): PuzzleBoard | null => {
    if (!puzzle) return null
    const moves = [...puzzle.moves, ...(tried ? [tried] : [])]
    const last = moves.at(-1)
    return {
      game: gameFrom(moves),
      interactive: status === 'thinking' || status === 'shown',
      lastMove: last ? { from: last.slice(0, 2), to: last.slice(2, 4) } : null,
      solution: status === 'shown' ? { from: puzzle.best.slice(0, 2), to: puzzle.best.slice(2, 4) } : null,
      badge: attempt ? { square: attempt.uci.slice(2, 4), classification: attempt.classification } : null,
    }
  }, [puzzle, tried, attempt, status])

  return {
    summary, list, puzzle, status, attempt, scheduled, playOn, loading, board,
    /** undefined: the engine is still on it. */
    why: puzzle && why?.id === puzzle.id ? why.walk : undefined,
    canPlayOn: status === 'right' && playOn === null,
    refresh, next, open, close, play, tryAgain, showSolution, startPlayOn, remove,
  }
}
