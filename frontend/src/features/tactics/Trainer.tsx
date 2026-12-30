import { useEffect, useRef, useState, type ReactNode } from 'react'
import { BoardStage } from '../../board/BoardStage'
import { useMoveKeys, type Steps } from '../../board/useMoveKeys'
import { StepButtons } from '../../board/StepButtons'
import { usePrefs } from '../../prefs'
import { Link, navigate } from '../../router'
import { useApp } from '../../state'
import { Button, Failed, Loading, Page } from '../../ui'
import { typeKey } from '../lessons/typed'
import type { Answer, FullPuzzle, Recorded } from './api'
import { CalculateSwitch, MoveNumbers } from './Calculate'
import { calculatesFirst, keepCalculating } from './entered'
import { MissedPuzzles, again, setOf, towards, type Restart } from './MissedPuzzles'
import { PuzzlePanel, firstHint } from './PuzzlePanel'
import { RatingBadge, type OwnRating } from './RatingBadge'
import { useKeys } from './useKeys'
import { usePuzzle, type Solver } from './usePuzzle'
import { useWhy } from './useWhy'

type Mark = 'good' | 'half' | 'bad'
/** `whole`: the whole line was entered before a piece moved. */
interface Result { puzzle: FullPuzzle; mark: Mark; whole?: boolean }

/** Where a session's puzzles come from, and where the answers go. */
export interface Source {
  /** The one to begin with. `done`: the ids of those already answered, when the session is being picked up again. */
  first: (done: string[]) => Promise<FullPuzzle | null>
  /** Record an answer. `next` in what comes back is the puzzle after it, or null when there are no more. */
  answer: (puzzle: FullPuzzle, answer: Answer) => Promise<Recorded>
  /** How many there are in all, for a list that knows once it's here. */
  total?: () => number | undefined
}

const BACK = { to: '/tactics', label: 'Tactics' }
/** How many of the session's results fit in the row of dots. */
const DOTS = 20
/** How long a solved puzzle stays before the next one comes by itself, for a student who has asked for that (ms). */
const AUTO_NEXT = 700
/** The same when it says that they saw the whole line, which takes a moment to read. */
const AUTO_NEXT_SEEN = 1800
/** The keys that name a square. */
const SQUARE_KEYS = [...'abcdefgh12345678']

/** One puzzle after another: the rated ones, a theme, or a set to go over again. With `count` it ends there, and with
 * `keep` the session is still where it was after a reload, or a look at another page. */
export function Trainer({ title, back = BACK, source, known = [], count: asked, keep, rated, extra, more = false, restart, empty }: {
  title: string
  back?: { to: string; label: string }
  source: Source
  known?: string[]
  count?: number
  keep?: string
  /** The student's rating to begin with, if these puzzles move it. */
  rated?: OwnRating
  /** Something more for the panel, under the rating. */
  extra?: ReactNode
  /** Whether another set like it can follow. */
  more?: boolean
  /** The address of this very set, if it has one, and how to start it over. */
  restart?: Restart
  empty: ReactNode
}) {
  const [results, setResults] = useState<Result[]>(() => recall(keep))
  const [puzzle, setPuzzle] = useState<FullPuzzle | null | undefined>(undefined)
  const [error, setError] = useState<string | null>(null)
  const count = asked ?? source.total?.()
  const over = results.length > 0 && (puzzle === null || (puzzle === undefined && count !== undefined && results.length >= count))

  // Only the last one asked for is wanted.
  const asking = useRef(0)
  const load = (done: Result[]) => {
    const mine = ++asking.current
    setError(null)
    source.first(done.map((r) => r.puzzle.id)).then(
      (first) => mine === asking.current && setPuzzle(first),
      (e: Error) => mine === asking.current && setError(e.message),
    )
  }
  useEffect(() => {
    if (!over) load(results)
    // Only to begin with: after that, each answer brings the next puzzle.
  }, [source])
  // Once it's over it's forgotten, so coming back starts a new set.
  useEffect(() => remember(keep, over ? [] : results), [keep, over, results])

  if (over) {
    const another = () => {
      setResults([])
      setPuzzle(undefined)
      load([])
    }
    return <Finished title={title} back={back} results={results} onMore={more ? another : undefined} restart={restart} />
  }
  if (error || !puzzle) {
    return (
      <Page title={title} back={back}>
        {error ? <Failed error={error} onRetry={() => load(results)} /> : puzzle === null ? empty : <Loading what="Finding a puzzle…" />}
      </Page>
    )
  }
  return (
    <Solving
      title={title} back={back} puzzle={puzzle} source={source} known={known} count={count} rated={rated} extra={extra}
      results={results} reopens={keep !== undefined}
      onResult={(r) => setResults((all) => [...all, r])}
      onNext={(next, n) => setPuzzle(count !== undefined && n >= count ? null : next)}
    />
  )
}

function Solving({ title, back, puzzle, source, known, count, rated, extra, results, reopens, onResult, onNext }: {
  title: string
  back: { to: string; label: string }
  puzzle: FullPuzzle
  source: Source
  known: string[]
  count?: number
  rated?: OwnRating
  extra?: ReactNode
  results: Result[]
  /** Whether the session waits while an earlier puzzle is opened again. */
  reopens: boolean
  onResult: (result: Result) => void
  onNext: (next: FullPuzzle | null, done: number) => void
}) {
  const [recorded, setRecorded] = useState<{ puzzle: FullPuzzle; result: Recorded } | null>(null)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  // The puzzle they've asked to go on from.
  const [leaving, setLeaving] = useState<FullPuzzle | null>(null)
  const wanted = leaving === puzzle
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
  const [calculate, setCalculate] = useState(calculatesFirst)
  // On a phone the settings (how hard, calculate first) are behind a button, so that a puzzle fits without scrolling.
  const [options, setOptions] = useState(false)
  const solver = usePuzzle(puzzle, {
    pace: 'practice',
    walk,
    calculate,
    onAnswer: (_, answer) => {
      onResult({ puzzle, mark: !answer.solved ? 'bad' : answer.hinted ? 'half' : 'good', whole: answer.calculated })
      send(puzzle, answer)
    },
  })
  const mine = recorded?.puzzle === puzzle ? recorded.result : null
  const done = solver.status === 'done'

  // The next puzzle normally comes with the answer to this one. If the student is quicker, it's as soon as it's here.
  const go = () => setLeaving(puzzle)
  useEffect(() => {
    if (!wanted || !mine) return
    setLeaving(null)
    onNext(mine.next, results.length)
  }, [wanted, mine])
  const lastOne = count !== undefined && results.length >= count
  const { autoNext } = usePrefs()
  // The puzzle they've shown an interest in staying with, by stepping back through it or using the panel.
  const [stayed, setStayed] = useState<FullPuzzle | null>(null)
  const stay = () => setStayed(puzzle)
  const onward = autoNext && done && solver.solved === true && !solver.hinted && !solver.retried && !lastOne && !!mine?.next && stayed !== puzzle
    // Where the line they entered fell short is worth reading.
    && (!solver.foreseen || solver.foreseen.full)
  useEffect(() => {
    if (!onward) return
    const timer = setTimeout(go, solver.foreseen ? AUTO_NEXT_SEEN : AUTO_NEXT)
    return () => clearTimeout(timer)
  }, [onward, puzzle])

  const showing = solver.status === 'showing'
  const hintFrom = firstHint(puzzle, solver, known)
  // While a line is being entered a square can be typed, as in the board-vision drills: its letter waits here for its
  // number. A letter is a square then and nothing else, so H isn't a hint and F doesn't turn the board round, from the
  // moment the puzzle is on the board.
  const { entry } = solver
  const naming = entry !== null || (calculate && solver.status === 'opening')
  const [typed, setTyped] = useState('')
  useEffect(() => setTyped(''), [puzzle, naming, entry?.line, entry?.from, entry?.refusal])
  const type = (key: string) => {
    const now = entry ? typeKey(typed, key) : null
    if (now === null) {
      if (key === 'Backspace') entry?.undo()
      return
    }
    if (now.length === 2) entry?.tap(now)
    setTyped(now.length === 2 ? '' : now)
  }
  const ready = entry !== null && entry.line.length > 0 && !solver.lookingBack
  useKeys(done || showing || ready, done ? go : showing ? solver.skip : () => entry?.check(), {
    others: done ? { r: () => !wanted && solver.retry() } : {
      h: () => solver.giveHint(hintFrom), s: solver.showSolution,
      ...(naming && Object.fromEntries([...SQUARE_KEYS, 'Backspace'].map((key) => [key, () => type(key)]))),
    },
  })
  const step = (to: number) => {
    stay()
    solver.step(to)
  }
  useMoveKeys(puzzleSteps(solver, step))

  return (
    <BoardStage
      title={title} back={back} board={solver.board} taken={false} flipKey={`puzzle ${puzzle.id}`}
      under={
        <>
          <StepButtons at={solver.shown} of={solver.reach} onStep={step} />
          {entry && !solver.lookingBack && <MoveNumbers line={entry.line} />}
        </>
      }
      meta={count !== undefined && count > 1 && <span>{Math.min(count, results.length + (done || solver.solved !== null ? 0 : 1))} of {count}</span>}
    >
      {/* Only once it’s over: before that the panel’s buttons are part of solving it. */}
      <div className={`tactics-panel puzzle ${options ? 'options-open' : ''}`} onPointerDownCapture={() => done && stay()}>
        <Button
          variant="quiet" icon="gear" className="tactics-options" aria-expanded={options}
          aria-label="Puzzle options" title="Puzzle options" onClick={() => setOptions(!options)}
        />
        {rated && <RatingBadge {...(recorded?.result ?? rated)} change={mine?.change ?? null} />}
        {extra}
        {count !== 1 && <Dots results={results} count={count} current={puzzle} links={reopens} />}
        <PuzzlePanel
          puzzle={puzzle} solver={solver} recorded={mine} hintFrom={hintFrom} number={results.length} walk={walk} typed={typed}
          next={{ label: lastOne ? 'See how you did' : 'Next puzzle', go, busy: wanted && !failed }} onStep={step}
        />
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}
        <CalculateSwitch
          on={calculate}
          onChange={(on) => {
            setCalculate(on)
            keepCalculating(on)
          }}
        />
      </div>
    </BoardStage>
  )
}

/** Where the arrow keys go in a puzzle: back over the moves so far while it's being solved, anywhere once it's over. */
export function puzzleSteps(solver: Solver, step = solver.step): Steps {
  return {
    back: () => step(solver.at - 1),
    forward: () => step(solver.at + 1),
    first: () => step(0),
    last: () => step(solver.reach),
  }
}

const HOW = { good: 'solved', half: 'solved with a hint', bad: 'missed' }

/** The session so far, a dot for each puzzle. With `links` each opens its puzzle again, but for the one that's on the
 * board already. */
function Dots({ results, count, current, links }: { results: Result[]; count?: number; current: FullPuzzle; links: boolean }) {
  const right = results.filter((r) => r.mark === 'good').length
  const left = count === undefined ? 0 : Math.max(0, Math.min(count, DOTS) - results.length)
  if (!results.length && !left) return null
  return (
    <div className="tactics-dots" role={links ? 'group' : 'img'} aria-label={`${right} of ${results.length} solved at the first try this time`}>
      {results.slice(-DOTS).map((r, i) => {
        const which = `Puzzle ${Math.max(0, results.length - DOTS) + i + 1}: ${HOW[r.mark]}${r.whole ? ', the whole line seen in advance' : ''}`
        const look = `${r.mark}${r.whole ? ' whole' : ''}`
        return links && r.puzzle.id !== current.id ? (
          <Link key={i} to={setOf([r.puzzle.id])} title={`${which}. Open it again`} aria-label={`${which}. Open it again`}><i className={look} /></Link>
        ) : (
          <i key={i} className={look} title={which} />
        )
      })}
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
  const words = results.length === 1
    ? (share === 1 ? 'That’s one more you know.' : missed.length ? 'Have another go while it’s fresh.' : 'It comes back tomorrow, so you can get it without the hint.')
    : share === 1 ? 'Every one at the first try. You’re ready for harder ones.'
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
