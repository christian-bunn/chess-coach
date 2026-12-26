import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { BoardStage } from '../../board/BoardStage'
import { useMoveKeys, type Steps } from '../../board/useMoveKeys'
import { StepButtons } from '../../review/Moves'
import { navigate } from '../../router'
import { useApp } from '../../state'
import { Button, Failed, Loading, Page } from '../../ui'
import type { Answer, FullPuzzle, Recorded } from './api'
import { MissedPuzzles, again, towards, type Restart } from './MissedPuzzles'
import { PuzzlePanel } from './PuzzlePanel'
import { RatingBadge, type OwnRating } from './RatingBadge'
import { useKeys } from './useKeys'
import { usePuzzle, type Solver } from './usePuzzle'
import { useWhy } from './useWhy'

type Mark = 'good' | 'half' | 'bad'
interface Result { puzzle: FullPuzzle; mark: Mark }

/** Where a session's puzzles come from, and where the answers go. */
export interface Source {
  first: () => Promise<FullPuzzle | null>
  /** Record an answer. `next` in what comes back is the puzzle after it, or null when there are no more. */
  answer: (puzzle: FullPuzzle, answer: Answer) => Promise<Recorded>
}

const BACK = { to: '/tactics', label: 'Tactics' }
/** How many of the session's results fit in the row of dots. */
const DOTS = 20

/** One puzzle after another: the rated ones, a theme, or a set to go over again. With `count` it ends there, and with
 * `keep` a counted session is still where it was after a reload. */
export function Trainer({ title, back = BACK, source, known = [], count, keep, rated, more = false, restart, empty }: {
  title: string
  back?: { to: string; label: string }
  source: Source
  known?: string[]
  count?: number
  keep?: string
  /** The student's rating to begin with, if these puzzles move it. */
  rated?: OwnRating
  /** Whether another set like it can follow. */
  more?: boolean
  /** The address of this very set, if it has one, and how to start it over. */
  restart?: Restart
  empty: ReactNode
}) {
  const [results, setResults] = useState<Result[]>(() => recall(keep))
  const [puzzle, setPuzzle] = useState<FullPuzzle | null | undefined>(undefined)
  const [error, setError] = useState<string | null>(null)
  const over = count !== undefined && results.length >= count && (puzzle === null || puzzle === undefined)

  const load = useCallback(() => {
    setError(null)
    source.first().then(setPuzzle, (e: Error) => setError(e.message))
  }, [source])
  useEffect(() => {
    if (!over) load()
    // Only to begin with: after that, each answer brings the next puzzle.
  }, [load])
  // Once it's over it's forgotten, so coming back starts a new set.
  useEffect(() => remember(keep, over ? [] : results), [keep, over, results])

  if (over || (puzzle === null && results.length > 0)) {
    const another = () => {
      setResults([])
      setPuzzle(undefined)
      load()
    }
    return <Finished title={title} back={back} results={results} onMore={more ? another : undefined} restart={restart} />
  }
  if (error || !puzzle) {
    return (
      <Page title={title} back={back}>
        {error ? <Failed error={error} onRetry={load} /> : puzzle === null ? empty : <Loading what="Finding a puzzle…" />}
      </Page>
    )
  }
  return (
    <Solving
      title={title} back={back} puzzle={puzzle} source={source} known={known} count={count} rated={rated} results={results}
      onResult={(r) => setResults((all) => [...all, r])}
      onNext={(next, n) => setPuzzle(count !== undefined && n >= count ? null : next)}
    />
  )
}

function Solving({ title, back, puzzle, source, known, count, rated, results, onResult, onNext }: {
  title: string
  back: { to: string; label: string }
  puzzle: FullPuzzle
  source: Source
  known: string[]
  count?: number
  rated?: OwnRating
  results: Result[]
  onResult: (result: Result) => void
  onNext: (next: FullPuzzle | null, done: number) => void
}) {
  const [recorded, setRecorded] = useState<{ puzzle: FullPuzzle; result: Recorded } | null>(null)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const [wanted, setWanted] = useState(false)
  const shown = useRef(puzzle)
  shown.current = puzzle

  const send = (answered: FullPuzzle, answer: Answer) => {
    setFailed(null)
    source.answer(answered, answer).then(
      (result) => shown.current === answered && setRecorded({ puzzle: answered, result }),
      (e: Error) => shown.current === answered && setFailed({ error: e.message, retry: () => send(answered, answer) }),
    )
  }
  const walk = useWhy(puzzle.id)
  const solver = usePuzzle(puzzle, {
    pace: 'practice',
    walk,
    onAnswer: (_, answer) => {
      onResult({ puzzle, mark: !answer.solved ? 'bad' : answer.hinted ? 'half' : 'good' })
      send(puzzle, answer)
    },
  })
  const mine = recorded?.puzzle === puzzle ? recorded.result : null
  const done = solver.status === 'done'

  // The next puzzle normally comes with the answer to this one. If the student is quicker, it's as soon as it's here.
  const go = () => setWanted(true)
  useEffect(() => {
    if (!wanted || !mine) return
    setWanted(false)
    onNext(mine.next, results.length)
  }, [wanted, mine])
  const lastOne = count !== undefined && results.length >= count
  useKeys(done, go)
  const steps = puzzleSteps(solver)
  useMoveKeys(steps)

  return (
    <BoardStage
      title={title} back={back} board={solver.board} taken={false}
      under={<StepButtons at={solver.shown} of={solver.reach} onStep={solver.look} />}
      meta={count !== undefined && <span>{Math.min(count, results.length + (done || solver.solved !== null ? 0 : 1))} of {count}</span>}
    >
      <div className="tactics-panel">
        {rated && <RatingBadge {...(recorded?.result ?? rated)} change={mine?.change ?? null} />}
        <Dots results={results} count={count} />
        <PuzzlePanel
          puzzle={puzzle} solver={solver} recorded={mine} known={known} number={results.length} walk={walk}
          next={{ label: lastOne ? 'See how you did' : 'Next puzzle', go, busy: wanted && !failed }}
        />
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}
      </div>
    </BoardStage>
  )
}

/** Where the arrow keys go in a puzzle: back over the moves so far while it's being solved, anywhere once it's over. */
export function puzzleSteps(solver: Solver): Steps {
  return {
    back: () => solver.look(solver.shown - 1),
    forward: () => solver.look(solver.shown + 1),
    first: () => solver.look(0),
    last: () => solver.look(solver.reach),
  }
}

/** The session so far, a dot for each puzzle. */
function Dots({ results, count }: { results: Result[]; count?: number }) {
  const right = results.filter((r) => r.mark === 'good').length
  const left = count === undefined ? 0 : Math.max(0, Math.min(count, DOTS) - results.length)
  if (!results.length && !left) return null
  return (
    <div className="tactics-dots" role="img" aria-label={`${right} of ${results.length} solved at the first try this time`}>
      {results.slice(-DOTS).map((r, i) => <i key={i} className={r.mark} />)}
      {Array.from({ length: left }, (_, i) => <i key={`left-${i}`} />)}
    </div>
  )
}

function Finished({ title, back, results, onMore, restart }: {
  title: string
  back: { to: string; label: string }
  results: Result[]
  onMore?: () => void
  restart?: Restart
}) {
  const { mistakes } = useApp()
  useEffect(() => mistakes.refresh(), [])
  const right = results.filter((r) => r.mark === 'good').length
  const helped = results.filter((r) => r.mark === 'half').length
  const missed = results.filter((r) => r.mark === 'bad').map((r) => r.puzzle)
  const share = right / results.length
  const retry = towards(again(missed), restart)
  // Whatever the main button is.
  useKeys(true, () => (missed.length ? (retry.to !== undefined ? navigate(retry.to) : retry.onClick()) : onMore ? onMore() : navigate('/')), { scrolls: true })
  const words =
    share === 1 ? 'Every one at the first try. You’re ready for harder ones.'
      : share >= 0.7 ? 'That’s a good set. The ones you missed are worth another look.'
        : share >= 0.4 ? 'You’re working at the right level. This is where you learn the most.'
          : 'A tough set. Go over the ones you missed while they’re fresh.'
  return (
    <Page title={title} back={back}>
      <div className="tactics-finished">
        <p className="tactics-score"><strong>{right}</strong> of {results.length}</p>
        <p>solved at the first try{helped > 0 && <>, and {helped} with a hint</>}</p>
        <p className="muted">{words}</p>
        <div className="tactics-buttons">
          {missed.length > 0 && <Button variant="primary" size="large" icon="refresh" {...retry}>{missed.length === 1 ? 'Try the missed one again' : 'Try the missed ones again'}</Button>}
          {onMore && <Button variant={missed.length ? 'plain' : 'primary'} size="large" onClick={onMore}>Another {results.length}</Button>}
          <Button variant={missed.length || onMore ? 'plain' : 'primary'} size="large" to="/">Home</Button>
        </div>
      </div>
      {missed.length > 0 && <MissedPuzzles puzzles={missed} restart={restart} />}
    </Page>
  )
}

const storage = (key: string) => `chess-coach.tactics.${key}`

function recall(key: string | undefined): Result[] {
  try {
    return key ? (JSON.parse(sessionStorage.getItem(storage(key)) ?? '[]') as Result[]) : []
  } catch {
    return []
  }
}

function remember(key: string | undefined, results: Result[]) {
  if (!key) return
  try {
    sessionStorage.setItem(storage(key), JSON.stringify(results))
  } catch {
    // A reload will start the set over; nothing recorded is lost.
  }
}
