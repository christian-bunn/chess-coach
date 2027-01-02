import { Chess, type Square } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Arrow } from 'react-chessboard'
import { BEST_ARROW } from '../../board/arrows'
import type { BoardProps, Mark } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { dayNumber } from '../home/days'
import { LineChart } from '../progress/LineChart'
import '../progress/progress.css'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Card, Chip, Failed, Grid, Icon, Loading, Page, ProgressBar, Tabs, type IconName } from '../../ui'
import { visionApi, type VisionDrill, type VisionQuestion } from './api'
import { useKeys } from './keys'
import './lessons.css'
import { firstSentence } from './sentence'
import { halfTyped, typeKey } from './typed'
import { useFetched } from './useFetched'
import { useApp } from '../../state'
import { toRead, useLine, useReadAloud } from './useLine'
import { useRun } from './useRun'

const BACK = { to: '/learn/vision', label: 'Board vision' }
const ICONS: Record<string, IconName> = {
  loose: 'eye', checks: 'bolt', captures: 'target', knight: 'compass', squares: 'search', names: 'pawn', colours: 'layers',
  follow: 'forward',
}

/** /learn/vision: the drills. /learn/vision/<drill>?level=3: one of them. */
export default function VisionPage() {
  const { parts } = useRoute()
  return parts[2] ? <DrillPage key={parts[2]} id={parts[2]} /> : <Drills />
}

function Drills() {
  const { value, error, again } = useFetched(visionApi.drills, '')
  return (
    <Page
      title="Board vision" back={{ to: '/learn', label: 'Learn' }}
      intro="The better you see the board, the fewer pieces you leave to be taken."
    >
      {error && <Failed error={error} onRetry={again} />}
      {!value && !error && <Loading />}
      {value && (
        <Grid min={300} rows>
          {value.drills.map((d) => {
            const best = d.best[String(d.level)]
            return (
              <Card key={d.id} to={`/learn/vision/${d.id}`} className="lessons-drill">
                <div className="lessons-drill-head">
                  <Icon name={ICONS[d.id] ?? 'eye'} size={28} />
                  {d.id === value.next && <Chip tone="accent">{d.runs ? 'Try this next' : 'Start here'}</Chip>}
                </div>
                <h2>{d.title}</h2>
                <p>
                  <span className="lessons-long">{d.why}</span>
                  <span className="lessons-short">{firstSentence(d.how)}</span>
                </p>
                <div className="lessons-drill-foot">
                  <Dots level={d.level} of={value.levels} />
                  <span>Level {d.level}</span>
                  {best !== undefined && <span>Best {best}</span>}
                </div>
              </Card>
            )
          })}
        </Grid>
      )}
    </Page>
  )
}

function Dots({ level, of }: { level: number; of: number }) {
  return <span className="lessons-dots" aria-hidden>{Array.from({ length: of }, (_, i) => <i key={i} className={i < level ? 'on' : ''} />)}</span>
}

function DrillPage({ id }: { id: string }) {
  const { query } = useRoute()
  const [played, setPlayed] = useState(0)
  const { value, error, again } = useFetched(visionApi.drills, String(played))
  const drill = value?.drills.find((d) => d.id === id)
  // Only a first load that fails has nothing to show. After a run it's asked again, and the score stays up whatever comes.
  if (error && !value) return <Page title="Board vision" back={BACK}><Failed error={error} onRetry={again} /></Page>
  if (!value) return <Loading />
  if (!drill) return <Page title="Board vision" back={BACK}><Failed error="There's no such drill." /></Page>
  const asked = Number(query.get('level'))
  const level = asked >= 1 && asked <= value.levels && Number.isInteger(asked) ? asked : null
  return <Drill drill={drill} levels={value.levels} chosen={level} onFinished={() => setPlayed((n) => n + 1)} />
}

const EMPTY = '8/8/8/8/8/8/8/8 w - - 0 1'

const FILES = [...'abcdefgh']
const RANKS = [...'12345678']
const TAP_OR_TYPE = 'Tap the squares, or type them: e4.'
/** How each drill is answered, with or without a mouse. */
const HOW_TO_ANSWER: Record<string, string> = {
  loose: TAP_OR_TYPE, captures: TAP_OR_TYPE, knight: TAP_OR_TYPE, squares: TAP_OR_TYPE,
  checks: 'Move the pieces, or type where from, then where to: g1 f3.',
  names: 'Tap the letter and the number, or type them: e4.',
  colours: 'Tap an answer, or press ← or →.',
  follow: TAP_OR_TYPE,
}
/** After time's up, how long the keys of a square's name do nothing. Someone typing fast is still typing. */
const HANDS_OFF = 1000
const FROM_GAMES = ['loose', 'checks', 'captures', 'follow']
const squaresIn = (text: string) => (text.match(/\b[a-h][1-8]\b/g) ?? []) as Square[]

/** The position a question is asked on: a real one, a lone knight, or an empty board. */
function positionOf(drill: string, question: VisionQuestion | undefined, knight: string | null, answered: boolean): Chess {
  if (question?.fen) return new Chess(question.fen)
  if (!question && FROM_GAMES.includes(drill)) return new Chess()
  const board = new Chess(EMPTY, { skipValidation: true })
  if (knight) board.put({ type: 'n', color: 'w' }, knight as Square)
  // A bishop shows which square it is without covering its colour.
  if (question?.kind === 'choice' && answered) for (const s of squaresIn(question.prompt)) board.put({ type: 'b', color: 'w' }, s)
  return board
}

function Drill({ drill, levels, chosen, onFinished }: { drill: VisionDrill; levels: number; chosen: number | null; onFinished: () => void }) {
  // The level stays put through a run, even when finishing it moves the student up.
  const [level, setLevel] = useState(chosen ?? drill.level)
  const run = useRun(drill, level)
  const { phase, question, answered, result } = run
  const live = phase === 'running' || phase === 'right' || phase === 'wrong'
  useEffect(() => {
    if (run.saves) onFinished()
  }, [run.saves])

  const pick = (to: number) => {
    setLevel(to)
    navigate(`/learn/vision/${drill.id}?level=${to}`, { replace: true })
  }
  // Follow the moves: an answer, right or wrong, is followed by its line played out on the board.
  const following = live && question !== undefined && question.line.length > 0
  const told = following && phase !== 'running'
  const line = useLine(following ? question : undefined, told)
  useMoveKeys(told
    ? { back: () => line.step(line.at - 1), forward: () => line.step(line.at + 1), first: () => line.step(0), last: () => line.step(line.of) }
    : null)
  const { coach, voiceAvailable } = useApp()
  const aloud = coach.voice && voiceAvailable
  const readAgain = useReadAloud(following && !told && aloud ? toRead(question.notation) : null)
  const lastOne = drill.questions !== null && run.at + 1 >= drill.questions
  const upNext = result && result.next_level !== level ? result.next_level : null
  const primary = phase === 'ready' || phase === 'over'
    ? (upNext ? () => pick(upNext) : run.start)
    : told ? (line.seen ? run.next : () => line.step(line.of))
    : phase === 'wrong' ? run.next : null
  const options = live && question?.kind === 'choice' ? question.options : []
  const choose = (option: string) => question && run.answer(option, wrongChoice(question))
  // A square can be typed wherever one is asked for. Its letter waits here for its number, and the whole name stays
  // to be seen until the next question. A quick player's next letter can come before that question does.
  const naming = live && question?.kind === 'name'
  const [typed, setTyped] = useState('')
  const letter = halfTyped(typed)
  useEffect(() => {
    setTyped((was) => halfTyped(was) ?? '')
  }, [question])
  const [settled, setSettled] = useState(true)
  useEffect(() => {
    if (live) return setSettled(false)
    setTyped('')
    const wait = window.setTimeout(() => setSettled(true), HANDS_OFF)
    return () => window.clearTimeout(wait)
  }, [live])
  const typing = (live || !settled) && question !== undefined && question.kind !== 'choice'
  const stage = useRef<HTMLDivElement>(null)
  const type = (key: string) => {
    const now = live && phase !== 'wrong' && !told ? typeKey(typed, key) : null
    if (now === null || !question) return
    if (now.length === 2) {
      if (phase !== 'running') return
      if (question.kind === 'name') run.answer(now, `It's ${question.answer[0]}, not ${now}.`)
      // The board gets a real click, so a typed square does just what a tapped one does, picking up a piece included.
      else stage.current?.querySelector<HTMLElement>(`[data-square="${now}"]`)?.click()
    }
    setTyped(now)
  }
  useKeys(primary, {
    ...Object.fromEntries(options.map((o, i) => [String(i + 1), () => choose(o)])),
    ...(options.length === 2 ? { ArrowLeft: () => choose(options[0]), ArrowRight: () => choose(options[1]) } : {}),
    ...(phase === 'over' && upNext ? { a: run.start } : {}),
    ...(following && !told && aloud ? { r: readAgain } : {}),
    // Taken even when they do nothing, so F never turns the board round in the middle of a square's name.
    ...(typing ? Object.fromEntries([...FILES, ...RANKS, 'Backspace'].map((key) => [key, () => type(key)])) : {}),
    // The first Escape takes back a letter that's waiting.
    ...(live ? { Escape: () => (letter ? setTyped('') : run.stop()) } : {}),
  })

  const shown = live ? question : undefined
  const knight = shown?.kind === 'route' ? (answered.found.at(-1) ?? shown.start) : null
  const wrong = phase === 'wrong'
  const position = useMemo(() => positionOf(drill.id, shown, knight, wrong), [drill.id, shown, knight, wrong])
  const game = line.game ?? position
  const blind = drill.id === 'colours' && live && phase !== 'wrong'

  const marks: Record<string, Mark> = {}
  const arrows: Arrow[] = []
  if (shown) {
    if (shown.kind === 'route' && shown.target) {
      for (const square of shown.avoid) marks[square] = 'bad'
      marks[shown.target] = phase === 'right' ? 'good' : 'chosen'
      if (phase === 'wrong') {
        if (answered.bad) marks[answered.bad] = 'bad'
        shown.answer.slice(1).forEach((to, i) => arrows.push({ startSquare: shown.answer[i], endSquare: to, color: BEST_ARROW }))
      }
    }
    if (shown.kind === 'name' && shown.target) {
      if (answered.bad) marks[answered.bad] = 'bad'
      marks[shown.target] = phase === 'right' ? 'good' : 'chosen'
    }
    if (shown.kind === 'square' || shown.kind === 'squares') {
      // After a line the answers are about its last position, so they're marked there and not on the way.
      if (phase === 'wrong' && (!following || line.atEnd)) for (const square of shown.answer) marks[square] = 'info'
      if (!told || line.at === 0 || line.atEnd) {
        for (const square of answered.found) marks[square] = 'good'
        if (answered.bad) marks[answered.bad] = 'bad'
      }
    }
    if (shown.kind === 'moves') {
      const found = phase === 'wrong' ? shown.answer : answered.found
      for (const uci of found) arrows.push({ startSquare: uci.slice(0, 2), endSquare: uci.slice(2, 4), color: BEST_ARROW })
      if (answered.bad) marks[answered.bad.slice(2, 4)] = 'bad'
    }
  }

  const tap = (square: string) => {
    setTyped('')
    if (!question || told) return
    if (question.kind === 'route') run.hop(square)
    else if (question.kind === 'square') run.answer(square, following ? `You said ${square}.` : `That's ${square}.`)
    else if (question.kind === 'squares' && (question.answer.includes(square) || question.notes[square])) run.answer(square, question.notes[square] ?? '')
  }
  const board: BoardProps = {
    game, orientation: shown?.side ?? 'white', userColor: game.turn(), interactive: phase === 'running' && question?.kind === 'moves',
    lastMove: line.lastMove, badge: null, arrows, marks, animate: line.glide,
    onMove: (uci) => {
      setTyped('')
      run.answer(uci, notCheck(game, uci, question?.answer.length ?? 0))
    },
    onSquare: question?.kind === 'moves' ? undefined : tap,
    coordinates: shown && !shown.labels ? false : undefined,
    caption: blind && shown ? squaresIn(shown.prompt).join('  ·  ') : undefined,
  }

  return (
    <div ref={stage} className={blind ? 'lessons-blind' : undefined}>
      <BoardStage
        title={drill.title} back={BACK} board={board} taken={false}
        under={following && <StepButtons at={line.at} of={told ? line.of : 0} onStep={line.step} />}
      >
        {live && question ? (
          <>
            {drill.questions === null
              ? <Clock left={run.left} total={drill.seconds} stopped={phase === 'wrong'} />
              : <p className="lessons-count">Question {run.at + 1} of {drill.questions}</p>}
            {following && (
              <p className="lessons-moves" aria-label="The moves">
                {question.notation.map((move, i) => (
                  <span key={i} className={told && line.at === i + 1 ? 'now' : ''}>{move}</span>
                ))}
              </p>
            )}
            <p className="lessons-ask">{question.prompt}</p>
            {options.length > 0 && (
              <div className="lessons-pair">
                {options.map((option) => (
                  <button
                    key={option} type="button"
                    onClick={(e) => {
                      // After a click, Enter is for going on. Someone going by Tab keeps their place.
                      if (e.detail > 0) e.currentTarget.blur()
                      choose(option)
                    }}
                    className={phase !== 'running' && question.answer.includes(option) ? 'right' : answered.bad === option ? 'wrong' : ''}
                  >
                    {option[0].toUpperCase() + option.slice(1)}
                  </button>
                ))}
              </div>
            )}
            {naming && (
              <div className="lessons-names">
                <Keys label="Letter" keys={FILES} chosen={letter} disabled={phase === 'wrong'} onPick={type} />
                <Keys label="Number" keys={RANKS} disabled={phase === 'wrong' || !letter} onPick={type} />
              </div>
            )}
            {typing && !naming && !told && (
              <p className="lessons-typed">
                {question.kind === 'moves' ? 'Or type from, then to' : 'Or type the square'}
                <kbd className={letter ? 'half' : ''}>{typed}</kbd>
              </p>
            )}
            {(question.kind === 'squares' || question.kind === 'moves') && (
              <p className="lessons-count">{answered.found.length} found{question.count ? ` of ${question.count}` : ''}</p>
            )}
            {question.kind === 'route' && (
              <p className="lessons-count">
                {answered.found.length} {answered.found.length === 1 ? 'move' : 'moves'} so far{question.count ? `, ${question.count} needed` : ''}
              </p>
            )}
            <div className="lessons-reply" aria-live="polite">
              {phase === 'wrong' && <Callout tone="bad" title="Not quite">{answered.message}{following && ` ${question.told}`}</Callout>}
              {told && phase === 'right' && <Callout tone="good" title="Right">{question.told}</Callout>}
            </div>
            <div className="lessons-actions">
              {told && !line.seen && <Button variant="primary" size="large" onClick={() => line.step(line.of)}>Skip to the end</Button>}
              {(told ? line.seen : phase === 'wrong') && (
                <Button variant="primary" size="large" onClick={run.next}>{told && lastOne ? 'See your score' : 'Go on'}</Button>
              )}
              {following && !told && aloud && (
                <Button icon="sound" onClick={readAgain} title="Read the moves again (R)">Hear it again</Button>
              )}
              <Button variant="quiet" icon="cross" onClick={run.stop} title="Stop this run (Esc). Nothing is saved.">Stop</Button>
            </div>
            <Score score={run.score} goal={drill.goal} streak={run.streak} />
          </>
        ) : phase === 'over' ? (
          <div className="lessons-over">
            <p className="muted">{drill.questions === null ? "Time's up" : 'That was the last question'}</p>
            <strong className="lessons-big" key={run.score}>{run.score}</strong>
            <p>{run.right} right, {run.wrong} wrong</p>
            {run.unsaved && <Failed error={`Your score isn't saved yet. ${run.unsaved}`} onRetry={run.save} />}
            {result && (
              <>
                {result.new_best ? <Chip tone="good"><Icon name="star" size={14} /> Your best at level {level}</Chip> : <p className="muted">Your best at level {level} is {result.best}.</p>}
                <Callout tone={upNext && upNext > level ? 'good' : 'accent'}>{result.message}</Callout>
              </>
            )}
            <div className="lessons-finished-actions">
              {upNext
                ? <Button variant="primary" size="large" onClick={() => pick(upNext)}>Go to level {upNext}</Button>
                : <Button variant="primary" size="large" icon="refresh" onClick={run.start}>Again</Button>}
              {upNext && <Button icon="refresh" onClick={run.start}>Level {level} again</Button>}
              <Button variant="quiet" to="/learn/vision">Another drill</Button>
            </div>
            <History drill={drill} level={level} />
          </div>
        ) : (
          <div className="lessons-ready">
            <h2>{drill.how}</h2>
            <p className="muted">{drill.why}</p>
            <div>
              <span className="lessons-label">Level</span>
              <Tabs
                label="Level" value={String(level)} onChange={(l) => pick(Number(l))}
                options={Array.from({ length: levels }, (_, i) => ({ id: String(i + 1), label: i + 1 }))}
              />
            </div>
            <ul className="lessons-rules">
              {HOW_TO_ANSWER[drill.id] && <li><Icon name="target" size={18} /> {HOW_TO_ANSWER[drill.id]}</li>}
              {drill.questions === null
                ? <li><Icon name="clock" size={18} /> {length(drill.seconds)}. The clock stops while you look at a mistake.</li>
                : <li><Icon name="clock" size={18} /> {drill.questions} questions and no clock. After each one, the moves are played out on the board.</li>}
              {drill.id === 'follow' && aloud && <li><Icon name="sound" size={18} /> The coach reads the moves aloud. Press R to hear them again.</li>}
              <li><Icon name="plus" size={18} /> A point for each right answer, and one off for each wrong one.</li>
              <li><Icon name="flag" size={18} /> {level < levels ? `${drill.goal} points move you up a level.` : `The goal at the top level is ${drill.goal} points.`}</li>
            </ul>
            {drill.best[String(level)] !== undefined && <p>Your best at this level: <strong>{drill.best[String(level)]}</strong></p>}
            {run.error && <Failed error={run.error} onRetry={run.retry} />}
            <Button variant="primary" size="large" icon="start" onClick={run.start} disabled={run.loading || !!run.error}>Start</Button>
            <History drill={drill} level={level} />
          </div>
        )}
      </BoardStage>
    </div>
  )
}

/** A row of keys to tap: the letters or the numbers of the squares. */
function Keys({ label, keys, chosen = null, disabled, onPick }: {
  label: string
  keys: string[]
  chosen?: string | null
  disabled: boolean
  onPick: (key: string) => void
}) {
  return (
    <div role="group" aria-label={label}>
      {keys.map((key) => (
        <button key={key} type="button" disabled={disabled} aria-pressed={key === chosen} onClick={() => onPick(key)}>{key}</button>
      ))}
    </div>
  )
}

/** Fewer runs than this don't make a line worth looking at. */
const A_FEW = 3

/** How the last runs at a level went. Scores at different levels can't be compared, so each has its own line. */
function History({ drill, level }: { drill: VisionDrill; level: number }) {
  const points = useMemo(
    () => drill.history.filter((run) => run.level === level).map(({ day, score }) => ({ day, value: score })),
    [drill.history, level],
  )
  if (points.length < A_FEW) return null
  return (
    <div className="lessons-history">
      <span className="lessons-label">Your last {points.length} runs at level {level}</span>
      <LineChart name="Score" main={points} from={dayNumber(points[0].day)} to={dayNumber(points[points.length - 1].day)} span={8} />
    </div>
  )
}

const length = (seconds: number) => (seconds === 60 ? 'One minute' : seconds === 120 ? 'Two minutes' : `${seconds} seconds`)

/** What was wrong with the other answer to a light-or-dark question. */
function wrongChoice(q: VisionQuestion): string {
  const shade = (s: string) => ((s.charCodeAt(0) + Number(s[1])) % 2 === 0 ? 'dark' : 'light')
  return `${squaresIn(q.prompt).map((s) => `${s} is ${shade(s)}`).join(' and ')}.`
}

function notCheck(game: Chess, uci: string, checks: number): string {
  const after = new Chess(game.fen())
  const { san } = after.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
  return `${san} isn't check. ${checks === 1 ? 'The arrow shows the one that is.' : 'The arrows show the ones that are.'}`
}

function Clock({ left, total, stopped }: { left: number; total: number; stopped: boolean }) {
  const seconds = Math.ceil(left)
  return (
    <div className={`lessons-clock ${stopped ? 'stopped' : ''} ${left <= 10 ? 'late' : ''}`}>
      <Icon name={stopped ? 'pause' : 'clock'} size={18} />
      <strong role="timer">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</strong>
      <span className="lessons-clock-bar" aria-hidden><i style={{ transform: `scaleX(${left / total})` }} /></span>
    </div>
  )
}

function Score({ score, goal, streak }: { score: number; goal: number; streak: number }) {
  return (
    <div className="lessons-score">
      <span className="lessons-big" key={score} aria-label={`Score ${score}`}>{score}</span>
      <div>
        <ProgressBar value={score / goal} label="Towards the next level" tone={score >= goal ? 'good' : 'accent'} />
        <span className="muted">
          {score >= goal ? 'Goal reached. Keep going!' : `${goal - score} to go`}
          {streak >= 3 && <b> · {streak} in a row</b>}
        </span>
      </div>
    </div>
  )
}
