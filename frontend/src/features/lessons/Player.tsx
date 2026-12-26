import { useMemo } from 'react'
import type { Arrow } from 'react-chessboard'
import { BEST_ARROW, MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps, Mark } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { navigate } from '../../router'
import { Button, Callout, Failed, Icon, Loading, Page } from '../../ui'
import { lessonsApi, type Lesson } from './api'
import { useKeys } from './keys'
import { useFetched } from './useFetched'
import { useLesson } from './useLesson'

const BACK = { to: '/learn/basics', label: 'Fundamentals' }
const YES = ['Right', 'That’s it', 'Yes', 'Good', 'Well spotted']

export function LessonPage({ id }: { id: string }) {
  const { value: lesson, error, again } = useFetched(() => lessonsApi.lesson(id), id)
  if (error) return <Page title="Fundamentals" back={BACK}><Failed error={error} onRetry={again} /></Page>
  if (!lesson) return <Loading />
  return <Player lesson={lesson} />
}

const arrow = (uci: string, color: string): Arrow => ({ startSquare: uci.slice(0, 2), endSquare: uci.slice(2, 4), color })

function Player({ lesson }: { lesson: Lesson }) {
  const run = useLesson(lesson)
  const { step, attempt, index } = run
  const { phase } = attempt
  const game = useMemo(() => gameFrom(attempt.line, step.fen), [attempt.line, step.fen])
  const last = attempt.line.at(-1)

  const marks: Record<string, Mark> = {}
  const arrows: Arrow[] = []
  if (attempt.line.length === 0) {
    for (const square of step.marks) marks[square] = 'info'
    for (const uci of step.arrows) arrows.push(arrow(uci, MOVE_ARROW))
  }
  if (step.type === 'squares') {
    for (const square of attempt.shown) marks[square] = 'info'
    for (const square of attempt.found) marks[square] = 'good'
    if (attempt.bad) marks[attempt.bad] = 'bad'
  }
  if (step.type === 'choice') {
    const option = step.options[attempt.picked.at(-1) ?? -1]
    if (option?.move) arrows.push(arrow(option.move, phase === 'right' ? BEST_ARROW : THREAT_ARROW))
  }
  if (step.type === 'move') {
    for (const uci of attempt.shown.slice(0, 1)) arrows.push(arrow(uci, BEST_ARROW))
    if (phase === 'wrong' && attempt.bad) {
      marks[attempt.bad.slice(2, 4)] = 'bad'
      if (attempt.refutation) arrows.push(arrow(attempt.refutation, THREAT_ARROW))
    }
    if (phase === 'right' && last) marks[(attempt.mine.at(-1) ?? last).slice(2, 4)] = 'good'
  }

  const board: BoardProps = {
    game, orientation: step.side, userColor: game.turn(), interactive: step.type === 'move' && phase === 'ask',
    lastMove: last ? squaresOf(last) : null, badge: null, arrows, marks, onMove: run.move,
    onSquare: step.type === 'squares' ? run.tap : undefined,
  }

  const ready = step.type === 'read' || phase === 'right'
  const after = lesson.after
  const primary = run.finished
    ? () => navigate(after ? `/learn/basics/${after.id}` : '/learn/basics')
    : ready ? run.next : step.type === 'move' && phase === 'wrong' ? run.retry : null
  const options = step.type === 'choice' ? step.options : []
  useKeys(primary, {
    ...(ready || run.finished ? {} : { h: run.hint }),
    ...Object.fromEntries(options.map((_, i) => [String(i + 1), () => run.choose(i)])),
  })

  return (
    <BoardStage title={lesson.title} back={BACK} board={board} taken={false}>
      <StepLine total={lesson.steps.length} at={run.finished ? lesson.steps.length : index} />
      {run.finished ? (
        <Finished lesson={lesson} firstTry={run.firstTry} onAgain={run.restart} />
      ) : (
        <>
          <div className="lessons-step" key={index}>
            {index === 0 && <p className="lessons-why">{lesson.why}</p>}
            <p className="lessons-text">{attempt.prompt}</p>
            {step.type === 'squares' && phase !== 'right' && (
              <p className="lessons-count">{attempt.found.length} of {step.count} found</p>
            )}
            {step.type === 'choice' && (
              <div className="lessons-options">
                {options.map((option, i) => {
                  const picked = attempt.picked.includes(i)
                  const right = picked && phase === 'right' && attempt.picked.at(-1) === i
                  const told = attempt.shown.includes(String(i))
                  return (
                    <button
                      key={option.text} type="button" onClick={() => run.choose(i)} disabled={picked || phase === 'right'}
                      className={`lessons-option ${right ? 'right' : picked ? 'wrong' : told ? 'told' : ''}`}
                    >
                      <span className="lessons-option-mark" aria-hidden>
                        {right ? <Icon name="check" size={16} /> : picked ? <Icon name="cross" size={16} /> : i + 1}
                      </span>
                      {option.text}
                    </button>
                  )
                })}
              </div>
            )}
          </div>
          <div className="lessons-reply" aria-live="polite">
            {run.error && <Failed error={run.error} />}
            {attempt.message && (
              phase === 'wrong'
                ? <Callout tone="bad" title="Not quite">{attempt.message}</Callout>
                : <Callout tone="good" title={phase === 'right' && step.type !== 'choice' ? YES[index % YES.length] : undefined}>{attempt.message}</Callout>
            )}
            {attempt.hinted && !ready && <Callout tone="accent" title="Hint">{attempt.hint}</Callout>}
          </div>
          <div className="lessons-actions">
            {ready && (
              <Button variant="primary" size="large" onClick={run.next}>
                {index === lesson.steps.length - 1 ? 'Finish' : 'Go on'}
              </Button>
            )}
            {step.type === 'move' && phase === 'wrong' && (
              <Button variant="primary" size="large" icon="refresh" onClick={run.retry}>Try again</Button>
            )}
            {!ready && !attempt.hinted && <Button variant="quiet" icon="bulb" onClick={run.hint}>Hint</Button>}
            {!ready && (attempt.hinted || phase === 'wrong') && attempt.shown.length === 0 && (
              <Button variant="quiet" icon="eye" onClick={run.showMe}>Show me</Button>
            )}
            {run.resumed && index > 0 && <Button variant="quiet" icon="first" onClick={run.restart}>From the start</Button>}
          </div>
        </>
      )}
    </BoardStage>
  )
}

/** How far through the lesson: a piece of the line for each step. */
function StepLine({ total, at }: { total: number; at: number }) {
  return (
    <div className="lessons-line" role="progressbar" aria-label="Steps done" aria-valuemin={0} aria-valuemax={total} aria-valuenow={at}>
      {Array.from({ length: total }, (_, i) => <span key={i} className={i < at ? 'done' : i === at ? 'now' : ''} />)}
    </div>
  )
}

function Finished({ lesson, firstTry, onAgain }: { lesson: Lesson; firstTry: number | null; onAgain: () => void }) {
  const total = lesson.steps.length
  return (
    <div className="lessons-finished">
      <Icon name="check" size={34} />
      <h2>Lesson done</h2>
      {firstTry !== null && (
        <p className="muted">{firstTry === total ? 'Every step right at the first try.' : `${firstTry} of ${total} steps right at the first try.`}</p>
      )}
      <blockquote>
        <span>To remember</span>
        {lesson.takeaway}
      </blockquote>
      <div className="lessons-finished-actions">
        {lesson.after
          ? <Button variant="primary" size="large" to={`/learn/basics/${lesson.after.id}`}>Next: {lesson.after.title}</Button>
          : <Button variant="primary" size="large" to="/learn/basics">Back to Fundamentals</Button>}
        {lesson.theme && <Button icon="target" to={`/tactics/theme/${lesson.theme}?count=8`}>Practise it in 8 puzzles</Button>}
        <Button variant="quiet" icon="refresh" onClick={onAgain}>Do it again</Button>
      </div>
    </div>
  )
}
