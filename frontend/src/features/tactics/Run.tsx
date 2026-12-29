import { useEffect, useMemo, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { Button, Callout, Failed, Icon, Loading, Page } from '../../ui'
import { tactics, type PastRun, type RunMode, type TacticsPuzzle } from './api'
import { PuzzleCard, again } from './MissedPuzzles'
import { LookingBack } from './PuzzlePanel'
import { RatingPath } from './RatingPath'
import { puzzleSteps } from './Trainer'
import { useKeys } from './useKeys'
import { usePuzzle } from './usePuzzle'

const LIVES = 3
const SPRINT_MS = 3 * 60 * 1000
/** A solved puzzle stays up this long before the next one. */
const PAUSE = 320
/** The most a run can be said to have taken (seconds): what the server accepts. */
const LONGEST = 24 * 60 * 60
const BACK = { to: '/tactics', label: 'Tactics' }

const ABOUT = {
  survival: {
    name: 'Survival', icon: 'heart',
    what: 'The puzzles start easy and keep getting harder. Three misses and it’s over.',
    how: ['No clock, so take your time.', 'A wrong move is a miss. You’re shown the right one, and the next puzzle waits until you’re ready.', 'You can skip one puzzle a run.', 'It climbs the same way every time, so your best score is a fair measure of how far you’ve come.'],
  },
  sprint: {
    name: 'Sprint', icon: 'bolt',
    what: 'Three minutes. Solve as many as you can.',
    how: ['Short puzzles, getting harder as you go.', 'A miss doesn’t end it. The clock stops while you look at the right move, and starts again when you go on.', 'Look at checks and captures first, and trust what you see.'],
  },
} as const

/** A run in progress. It's kept in this tab, so a reload picks it up where it was. */
interface Going {
  puzzles: TacticsPuzzle[]
  /** Solved or not, for each puzzle answered. */
  results: boolean[]
  started: number
  /** How long the page has been open and in sight (ms). A Survival can be left and come back to, so the time since it
   * started says nothing. */
  spent?: number
  best: number | null
  /** The one skip of a Survival has been used. */
  skipped?: boolean
  /** A Sprint's clock stops while a miss is looked at: how long it has been stopped in all (ms), and since when it's
   * stopped now. */
  paused?: number
  pausedAt?: number | null
}

/** How long a Sprint's clock has run (ms). */
const ran = (run: Going, now = Date.now()) => (run.pausedAt ?? now) - run.started - (run.paused ?? 0)

interface Saved { best: number | null; record: boolean; recent: number[] }

/** A finished run. It's kept in this tab too, for coming back to after a look at one of its puzzles. */
interface Over {
  /** When it started, which says which run it is. */
  id: number
  score: number
  seconds: number
  /** The ones that were answered. */
  puzzles: TacticsPuzzle[]
  results: boolean[]
  /** On its way to the server or there already, so it isn't recorded twice. */
  sent?: boolean
  saved?: Saved
}

export function Run({ mode }: { mode: RunMode }) {
  const [going, setGoing] = useState<Going | null>(() => recall(mode))
  const [over, setOver] = useState<Over | null>(() => recallOver(mode))
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => remember(mode, going), [mode, going])

  const start = () => {
    if (starting) return
    setStarting(true)
    setError(null)
    tactics.startRun(mode).then(
      ({ puzzles, best }) => {
        setStarting(false)
        setOver(null)
        rememberOver(mode, null)
        setGoing({ puzzles, best, results: [], started: Date.now(), spent: 0 })
      },
      (e: Error) => {
        setStarting(false)
        setError(e.message)
      },
    )
  }
  const finish = (run: Going) => {
    const ms = mode === 'sprint' ? Math.min(ran(run), SPRINT_MS) : (run.spent ?? 0)
    const done: Over = {
      id: run.started, score: run.results.filter(Boolean).length,
      seconds: Math.min(LONGEST, Math.max(0, Math.round(ms / 1000))),
      puzzles: run.puzzles.slice(0, run.results.length), results: run.results,
    }
    setGoing(null)
    setOver(done)
    rememberOver(mode, done)
    markPage(done.id)
  }

  if (going) {
    return (
      <Running
        key={going.started} mode={mode} going={going} onFinish={finish}
        onResult={(solved, spent) => setGoing((run) => run && {
          ...run, spent, results: [...run.results, solved],
          // The clock of a Sprint stops at a miss, until they go on.
          pausedAt: mode === 'sprint' && !solved ? Date.now() : run.pausedAt,
        })}
        onGoOn={() => setGoing((run) => (run && run.pausedAt != null
          ? { ...run, paused: (run.paused ?? 0) + Math.max(0, Date.now() - run.pausedAt), pausedAt: null }
          : run))}
        // Without it in the list, the next one takes its place.
        onSkip={() => setGoing((run) => run && { ...run, skipped: true, puzzles: run.puzzles.filter((_, i) => i !== run.results.length) })}
      />
    )
  }
  if (over) return <Results mode={mode} over={over} onAgain={start} starting={starting} error={error} />
  return <Ready mode={mode} onStart={start} starting={starting} error={error} />
}

function Ready({ mode, onStart, starting, error }: { mode: RunMode; onStart: () => void; starting: boolean; error: string | null }) {
  const about = ABOUT[mode]
  const [past, setPast] = useState<{ best: number | null; recent: PastRun[] } | null>(null)
  useEffect(() => {
    tactics.overview().then((o) => setPast(o.runs[mode]), () => {})
  }, [mode])
  const best = past?.best ?? null
  const scores = useMemo(() => past?.recent.map(({ at, score }) => ({ at, rating: score })) ?? [], [past])
  useKeys(!starting, onStart)
  const board = useMemo((): BoardProps => ({
    game: new Chess(), orientation: 'white', interactive: false, userColor: 'w', lastMove: null, badge: null, arrows: [], onMove: () => {},
  }), [])
  return (
    <BoardStage title={about.name} back={BACK} board={board} taken={false} idle>
      <div className="tactics-panel">
        <p className="tactics-what">{about.what}</p>
        <ul className="tactics-spot">{about.how.map((line) => <li key={line}>{line}</li>)}</ul>
        {best !== null && <p className="tactics-best"><Icon name="trophy" /> Your best is <strong>{best}</strong></p>}
        <div className="tactics-buttons">
          <Button variant="primary" size="large" icon={about.icon} onClick={onStart} disabled={starting}>
            {starting ? 'Getting the puzzles…' : 'Start'}
          </Button>
        </div>
        {error && <Failed error={error} onRetry={onStart} />}
        {scores.length > 1 && (
          <div>
            <h3>Your last {scores.length} runs</h3>
            <RatingPath history={scores} span={6} label="Your scores lately" />
          </div>
        )}
      </div>
    </BoardStage>
  )
}

function Running({ mode, going, onResult, onGoOn, onSkip, onFinish }: {
  mode: RunMode
  going: Going
  onResult: (solved: boolean, spent: number) => void
  /** The miss has been looked at: a Sprint's clock starts again. */
  onGoOn: () => void
  onSkip: () => void
  onFinish: (run: Going) => void
}) {
  // The puzzle on the board. A solved one stays for a moment after its result is in.
  const [at, setAt] = useState(going.results.length)
  const latest = useRef(going)
  latest.current = going
  const finished = useRef(false)
  const spent = useRef(going.spent ?? 0)
  useEffect(() => {
    if (mode !== 'survival') return
    let before = Date.now()
    const tick = setInterval(() => {
      const now = Date.now()
      // A longer gap than a tick's means the computer was asleep.
      if (!document.hidden) spent.current += Math.max(0, Math.min(now - before, 2000))
      before = now
      if (!finished.current) remember(mode, { ...latest.current, spent: spent.current })
    }, 1000)
    return () => clearInterval(tick)
  }, [mode])
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  const finish = () => {
    if (finished.current) return
    finished.current = true
    onFinish({ ...latest.current, spent: spent.current })
  }

  /** On to the next puzzle, or to the results if that was the last. */
  const moveOn = () => {
    onGoOn()
    const { results, puzzles } = latest.current
    const lost = mode === 'survival' && results.filter((r) => !r).length >= LIVES
    if (lost || results.length >= puzzles.length) finish()
    else setAt(results.length)
  }

  const misses = going.results.filter((solved) => !solved).length
  const score = going.results.length - misses
  const puzzle = going.puzzles[Math.min(at, going.puzzles.length - 1)]
  const solver = usePuzzle(puzzle, {
    pace: 'run',
    onAnswer: (answered, answer) => {
      onResult(answer.solved, spent.current)
      // The run goes on whether or not this arrives.
      tactics.result(answered.id, mode, answer).catch(() => {})
    },
    onDone: (_, solved) => {
      // A miss stays on the board until they say so: it's worth a look. (A Sprint's clock is stopped meanwhile.)
      if (!solved) return
      timer.current = setTimeout(moveOn, PAUSE)
    },
  })
  // Reloaded between the last miss and the results, or while a miss was being looked at: the next puzzle is up, so the
  // clock goes again.
  useEffect(() => {
    if ((mode === 'survival' && misses >= LIVES) || at >= going.puzzles.length) finish()
    else onGoOn()
  }, [])

  const about = ABOUT[mode]
  /** The run waits here for the Next button. */
  const missed = solver.solved === false && (solver.status === 'showing' || solver.status === 'done')
  const wasLast = (mode === 'survival' && misses >= LIVES) || going.results.length >= going.puzzles.length
  const [stopping, setStopping] = useState(false)
  useKeys(missed, moveOn)
  useMoveKeys(puzzleSteps(solver))
  return (
    <BoardStage
      title={about.name} back={BACK} board={solver.board} taken={false} flipKey={`puzzle ${puzzle.id}`}
      under={<StepButtons at={solver.at} of={solver.reach} onStep={solver.step} />}
      actions={stopping ? (
        <span className="tactics-stop" role="group" aria-label="End this run?">
          <span>End this run?</span>
          <Button size="small" variant="danger" onClick={finish}>End it</Button>
          <Button size="small" onClick={() => setStopping(false)}>Keep going</Button>
        </span>
      ) : (
        <Button size="small" variant="quiet" icon="flag" onClick={() => setStopping(true)}>Stop here</Button>
      )}
    >
      <div className="tactics-panel tactics-hud">
        <div className="tactics-run">
          <p className="tactics-count"><strong key={score}>{score}</strong><span className="muted">solved</span></p>
          {mode === 'survival'
            ? <Lives left={LIVES - misses} />
            : <Countdown ends={going.started + SPRINT_MS + (going.paused ?? 0)} stoppedAt={going.pausedAt ?? null} onEnd={finish} />}
        </div>
        <div className="tactics-task">
          <span className={`tactics-side ${puzzle.side}`} aria-hidden />
          <div>
            <strong>{missed ? 'It was this one' : `${puzzle.side === 'white' ? 'White' : 'Black'} to play`}</strong>
            <span className="muted">{missed ? `Puzzle rating ${puzzle.rating}` : `Puzzle ${at + 1}${solver.answer > 0 ? `, move ${solver.answer + 1}` : ''}`}</span>
          </div>
        </div>
        {missed && (
          <>
            {solver.verdict?.result === 'wrong' && solver.verdict.text && <Callout tone="bad">{solver.verdict.text}</Callout>}
            <div className="tactics-buttons">
              <Button variant="primary" size="large" icon="forward" onClick={moveOn}>{wasLast ? 'See how you did' : 'Next puzzle'}</Button>
            </div>
          </>
        )}
        {solver.lookingBack && <LookingBack solver={solver} />}
        {(solver.verdict?.result === 'close' || solver.verdict?.result === 'unchecked') && solver.status !== 'checking' && <Callout tone="info">{solver.verdict.text}</Callout>}
        {mode === 'survival' && !missed && !going.skipped && at < going.puzzles.length - 1 && (
          <div className="tactics-buttons">
            <Button size="small" icon="forward" title="You can skip one puzzle a run" onClick={onSkip} disabled={solver.status !== 'solving'}>Skip this one</Button>
          </div>
        )}
        <div className="tactics-dots" role="img" aria-label={`${score} solved, ${misses} missed`}>
          {going.results.slice(-40).map((solved, i) => <i key={i} className={solved ? 'good' : 'bad'} />)}
        </div>
        {going.best !== null && (
          <p className="tactics-best">
            <Icon name="trophy" />
            {score > going.best ? <strong>That’s a new best</strong> : <>Your best is <strong>{going.best}</strong></>}
          </p>
        )}
      </div>
    </BoardStage>
  )
}

function Lives({ left }: { left: number }) {
  return (
    <div className="tactics-lives" role="img" aria-label={`${left} ${left === 1 ? 'miss' : 'misses'} left`}>
      {Array.from({ length: LIVES }, (_, i) => <Icon key={i} name="heart" size={30} className={`icon ${i < left ? '' : 'lost'}`} />)}
    </div>
  )
}

/** A Sprint's clock. While it's stopped (`stoppedAt`, the time it stopped at) it shows what was left then, and can't run out. */
function Countdown({ ends, stoppedAt, onEnd }: { ends: number; stoppedAt: number | null; onEnd: () => void }) {
  const [now, setNow] = useState(Date.now)
  const end = useRef(onEnd)
  end.current = onEnd
  useEffect(() => {
    if (stoppedAt !== null) return
    const tick = () => {
      setNow(Date.now())
      if (Date.now() >= ends) end.current()
    }
    tick()
    const timer = setInterval(tick, 200)
    return () => clearInterval(timer)
  }, [ends, stoppedAt])
  const left = Math.max(0, Math.ceil((ends - (stoppedAt ?? now)) / 1000))
  return (
    <p className={`tactics-clock ${stoppedAt !== null ? 'stopped' : left <= 10 ? 'low' : ''}`} role="timer" title={stoppedAt !== null ? 'The clock is stopped until you go on' : undefined}>
      <Icon name={stoppedAt !== null ? 'pause' : 'clock'} /> {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
    </p>
  )
}

function Results({ mode, over, onAgain, starting, error }: {
  mode: RunMode
  over: Over
  onAgain: () => void
  starting: boolean
  error: string | null
}) {
  const [saved, setSaved] = useState<Saved | null>(over.saved ?? null)
  const [failed, setFailed] = useState<string | null>(null)
  const sent = useRef(over.sent ?? false)
  const save = () => {
    if (sent.current) return
    sent.current = true
    setFailed(null)
    // Noted as it goes, not when it's back: the student may have left the page by then.
    noteOver(mode, over.id, { sent: true })
    tactics.finishRun(mode, over.score, over.seconds).then(
      (saved) => {
        noteOver(mode, over.id, { saved })
        setSaved(saved)
      },
      (e: Error) => {
        sent.current = false
        noteOver(mode, over.id, { sent: false })
        setFailed(e.message)
      },
    )
  }
  useEffect(save, [])
  useKeys(!starting, onAgain, { scrolls: true })

  const missed = over.puzzles.filter((_, i) => !over.results[i])
  const solved = over.puzzles.filter((_, i) => over.results[i])
  const streak = longestStreak(over.results)
  const hardest = Math.max(0, ...solved.map((p) => p.rating))
  const minutes = Math.floor(over.seconds / 60)
  return (
    <Page title={ABOUT[mode].name} back={BACK}>
      <div className={`tactics-finished ${saved?.record ? 'record' : ''}`}>
        {saved?.record && <p className="tactics-new-best"><Icon name="trophy" /> {saved.best === null ? 'Your first score' : 'New best'}</p>}
        <p className="tactics-score"><strong>{over.score}</strong> solved</p>
        <p className="muted">
          {hardest > 0 && <>The hardest was rated {hardest}. </>}
          {mode === 'survival' && over.score > 0 && <>It took {minutes ? `${minutes} min ${over.seconds % 60} s` : `${over.seconds} seconds`}. </>}
          {saved && !saved.record && saved.best !== null && (over.score === saved.best ? 'That equals your best.' : `Your best is ${saved.best}.`)}
        </p>
        {over.results.length > 0 && (
          <p className="muted">
            {Math.round((over.score / over.results.length) * 100)}% right, {over.score} of {over.results.length}.
            {streak > 1 && <> Your longest streak was {streak} in a row.</>}
          </p>
        )}
        {saved && saved.recent.length > 1 && <p className="muted">Lately: {saved.recent.join(', ')}</p>}
        <div className="tactics-buttons">
          <Button variant="primary" size="large" icon="refresh" onClick={onAgain} disabled={starting}>{starting ? 'Getting the puzzles…' : 'Go again'}</Button>
          {missed.length > 0 && <Button size="large" to={again(missed)}>{missed.length === 1 ? 'Try the missed one' : 'Try the missed ones'}</Button>}
        </div>
        {failed && <Failed error={`Your score isn’t saved yet. ${failed}`} onRetry={save} />}
        {error && <Failed error={error} onRetry={onAgain} />}
      </div>
      {over.puzzles.length > 0 && (
        <>
          <h2>The puzzles in this run</h2>
          <div className="tactics-missed">
            {over.puzzles.map((p, i) => <PuzzleCard key={p.id} puzzle={p} ok={over.results[i]} />)}
          </div>
        </>
      )}
      {!saved && !failed && !over.sent && <Loading what="Saving your score…" />}
    </Page>
  )
}

const storage = (mode: RunMode) => `chess-coach.tactics.run.${mode}`

function recall(mode: RunMode): Going | null {
  try {
    return JSON.parse(sessionStorage.getItem(storage(mode)) ?? 'null') as Going | null
  } catch {
    return null
  }
}

function remember(mode: RunMode, going: Going | null) {
  try {
    if (going) sessionStorage.setItem(storage(mode), JSON.stringify(going))
    else sessionStorage.removeItem(storage(mode))
  } catch {
    // It only means a reload starts over.
  }
}

function longestStreak(results: boolean[]): number {
  let longest = 0
  let now = 0
  for (const solved of results) {
    now = solved ? now + 1 : 0
    longest = Math.max(longest, now)
  }
  return longest
}

// The results of a run belong to the page they were first shown on. The browser's Back returns to that page and finds
// them; a link to Survival is a new page, and starts afresh.

const overStorage = (mode: RunMode) => `${storage(mode)}.over`

function markPage(id: number) {
  window.history.replaceState({ ...(window.history.state as object | null), run: id }, '')
}

function readOver(mode: RunMode): Over | null {
  try {
    return JSON.parse(sessionStorage.getItem(overStorage(mode)) ?? 'null') as Over | null
  } catch {
    return null
  }
}

function recallOver(mode: RunMode): Over | null {
  const over = readOver(mode)
  return over && (window.history.state as { run?: number } | null)?.run === over.id ? over : null
}

function rememberOver(mode: RunMode, over: Over | null) {
  try {
    if (over) sessionStorage.setItem(overStorage(mode), JSON.stringify(over))
    else sessionStorage.removeItem(overStorage(mode))
  } catch {
    // It only means Back finds the start of a new run.
  }
}

/** Add what's become of a run, if it's still the one that's kept. */
function noteOver(mode: RunMode, id: number, change: Partial<Over>) {
  const over = readOver(mode)
  if (over?.id === id) rememberOver(mode, { ...over, ...change })
}
