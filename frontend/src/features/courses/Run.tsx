import { useEffect, useRef, useState, type ReactNode } from 'react'
import { BEST_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { GOOD_GRADES } from '../../board/grades'
import { analyseAddress } from '../../board/links'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { navigate } from '../../router'
import { useApp } from '../../state'
import { fromNow } from '../../time'
import { Button, Callout, Chip, Icon, ProgressBar } from '../../ui'
import type * as api from './api'
import { count, isMine, label, learnedToday, newLines, runAddress, type Mode, type Queue } from './lines'
import { Moves } from './Moves'
import { useKeys } from './useKeys'
import { useQueue, type Step } from './useQueue'
import { forgetRun, useRun } from './useRun'

const PLENTY = 3 // new lines in a day, before it's worth stopping to let them sink in
const REACTIONS = ['Yes', "That's it", 'Right', 'Good', 'Exactly']

/** A line on the board: learning it with its moves shown, or playing it from memory. */
export function Run({ course, line, mode, queue, finished, onRecorded, afresh }: {
  course: api.Course
  line: api.CourseLine
  mode: Mode
  /** What the session goes on to. */
  queue: Queue
  /** Coming back to this line after finishing it: how many of its moves were on the board. */
  finished: number | null
  onRecorded: (progress: api.LineProgress) => void
  /** The next address is a new run, even if it's this line's again. */
  afresh: () => void
}) {
  const { playFrom } = useApp()
  const run = useRun(course, line, mode, finished !== null, onRecorded)
  const { at, status } = run
  const session = useQueue(course, line, mode, queue, run)
  const { next } = session
  // An earlier position being looked at. While the line is being played, null is the position to move from.
  const [look, setLook] = useState<number | null>(finished !== null && finished < at ? finished : null)
  const home = `/learn/courses/${course.id}`
  const done = status === 'done'
  const lookingBack = look !== null && !done
  const yourTurn = status === 'thinking' || status === 'wrong'
  const them = course.side === 'white' ? 'Black' : 'White'
  const onBoard = look ?? at

  // A new move brings the board back to where the line has got to.
  const seen = useRef(at)
  useEffect(() => {
    if (seen.current === at) return
    seen.current = at
    setLook(null)
  }, [at])
  const step = (ply: number) => setLook(ply >= at && !done ? null : Math.max(0, Math.min(at, ply)))
  useMoveKeys(at > 0 ? {
    back: () => step(onBoard - 1),
    forward: () => step(onBoard + 1),
    first: () => step(0),
    last: () => step(at),
  } : null)

  const goTo = (address: string) => {
    afresh()
    navigate(address, { replace: true })
  }
  const thisLine = (how: Mode) => {
    forgetRun(course.id, line.id)
    goTo(runAddress(course.id, line.id, how, session.queue))
  }

  const primary: { text: string; go: () => void } | null =
    status === 'intro'
      ? { text: 'Start', go: run.begin }
      : lookingBack
        ? { text: 'Back to your move', go: () => setLook(null) }
        : status === 'wrong' && mode === 'review' && !run.shown
          ? { text: run.hinted ? 'Show me' : 'Give me a hint', go: run.help }
          : done && run.unsaved
            ? { text: 'Try saving again', go: () => void run.record() }
            : !done || !run.recorded
              ? null
              : mode === 'learn'
                ? { text: 'Play it from memory', go: () => thisLine('review') }
                : session.stuck
                  ? { text: 'Look again', go: session.lookAgain }
                  : next && session.nextTo
                    ? { text: nextLabel(next), go: () => goTo(session.nextTo!) }
                    : next === null
                      ? { text: queue.everything ? 'All courses' : 'Back to the course', go: () => navigate(queue.everything ? '/learn/courses' : home) }
                      : null
  const canAsk = yourTurn && mode === 'review' && !run.shown && !lookingBack
  useKeys(primary?.go ?? null, canAsk ? { h: run.help } : {})

  const last = line.moves[onBoard - 1]
  const target = yourTurn && run.shown && !lookingBack ? squaresOf(line.moves[at]) : null
  const soFar = line.moves.slice(0, onBoard)
  const game = gameFrom(soFar)
  const { left } = session
  return (
    <BoardStage
      // From memory, the line's name would give the game away.
      title={mode === 'review' && !done ? course.name : line.title}
      meta={mode === 'review' && !done ? null : <span>{course.name}</span>}
      back={{ to: home, label: 'Course' }}
      taken={false}
      board={{
        game, orientation: course.side, userColor: course.side === 'white' ? 'w' : 'b',
        interactive: yourTurn && !lookingBack, lastMove: last ? squaresOf(last) : null, badge: null,
        arrows: target ? [{ startSquare: target.from, endSquare: target.to, color: BEST_ARROW }] : [],
        highlight: canAsk && run.hinted ? squaresOf(line.moves[at]).from : null,
        marks: status === 'wrong' && run.wrong && !lookingBack ? { [run.wrong.uci.slice(2, 4)]: 'bad' } : undefined,
        onMove: run.move, animate: look === null,
      }}
      under={status !== 'intro' && <StepButtons at={onBoard} of={at} onStep={step} />}
    >
      <div className="courses-run">
        <header className="courses-run-head">
          <Chip tone={mode === 'learn' ? 'accent' : 'info'}>{mode === 'learn' ? 'Learning' : 'From memory'}</Chip>
          <ProgressBar value={at / line.moves.length} label="How far through the line" tone={done ? 'good' : 'accent'} />
          {mode === 'review' && left !== undefined && left !== null && left > 0 && (queue.everything || queue.lines || left > 1) && (
            <span className="muted">{left} left</span>
          )}
        </header>
        <div className="courses-run-body">
          {status === 'intro' ? (
            <Intro title={course.chapters[line.chapter]} text={course.intros[line.chapter]} />
          ) : done ? (
            <Done
              course={course} line={line} mode={mode} run={run} onStep={step}
              caughtUp={queue.everything && run.recorded !== null && next === null} stuck={mode === 'review' ? session.stuck : null}
            >
              <div className="courses-actions">
                {primary && <Button variant="primary" size="large" icon="forward" onClick={primary.go}>{primary.text}</Button>}
                {onBoard > 0 && !game.isGameOver() && (
                  <Button
                    icon="pawn" title="Play a game from the position on the board"
                    onClick={() => playFrom({
                      moves: soFar, side: course.side, name: course.name,
                      back: `${runAddress(course.id, line.id, mode, queue)}&finished=${onBoard}`,
                    })}
                  >
                    Play on from here
                  </Button>
                )}
                <Button to={analyseAddress({ moves: line.moves, at: onBoard, side: course.side })} icon="search">Analyse this</Button>
                {mode === 'review' && !(next?.course === course.id && next.line === line.id) && (
                  <Button icon="refresh" onClick={() => thisLine('review')}>Again</Button>
                )}
                {mode === 'review' && run.missed.length > 0 && (
                  <Button icon="eye" onClick={() => thisLine('learn')}>See the moves again</Button>
                )}
              </div>
              <Moves course={course} line={line} upTo={at} shown={onBoard} onPick={step} />
              {onBoard > 0 && <Story line={line} at={onBoard - 1} quiet />}
            </Done>
          ) : lookingBack ? (
            <>
              {onBoard > 0
                ? <Story line={line} at={onBoard - 1} quiet />
                : <p className="courses-prompt">This is where the line starts.</p>}
              <div className="courses-actions">
                <Button variant="primary" icon="forward" onClick={() => setLook(null)}>Back to your move</Button>
              </div>
            </>
          ) : at < run.skip ? (
            <p className="courses-prompt">You know how this one starts, so here are the first moves…</p>
          ) : mode === 'learn' ? (
            <Learning course={course} line={line} run={run} them={them} />
          ) : (
            <Remembering course={course} line={line} run={run} them={them} />
          )}
        </div>
        {!done && (
          <footer className="courses-run-foot">
            {!lookingBack && (primary || canAsk || session.skipTo) && (
              <div className="courses-actions">
                {primary && (
                  <Button variant="primary" icon={status === 'intro' ? 'start' : run.hinted ? 'eye' : 'bulb'} onClick={primary.go}>{primary.text}</Button>
                )}
                {canAsk && status !== 'wrong' && (
                  <Button
                    icon={run.hinted ? 'eye' : 'bulb'} onClick={run.help}
                    title={`${run.hinted ? 'Draw the move on the board' : 'Point at the piece to move'} (H). It counts as one to go over.`}
                  >
                    {run.hinted ? 'Show me' : 'Hint'}
                  </Button>
                )}
                {session.skipTo && (
                  <Button variant="quiet" icon="forward" title="Come back to this line after the others" onClick={() => goTo(session.skipTo!)}>
                    Skip for now
                  </Button>
                )}
              </div>
            )}
            {at > 0 && <Moves course={course} line={line} upTo={at} shown={onBoard} onPick={step} />}
          </footer>
        )}
      </div>
    </BoardStage>
  )
}

const nextLabel = (next: Step) =>
  next.kind === 'learn'
    ? `Learn: ${next.title}`
    : next.kind === 'review'
      ? 'Next line to review'
      : `Once more: ${next.title || 'one from earlier'}`

function Intro({ title, text }: { title: string; text: string }) {
  return (
    <div className="courses-intro">
      <span className="courses-kicker">New chapter</span>
      <h2>{title}</h2>
      <p>{text}</p>
    </div>
  )
}

/** A move with its story: the plan first, then, smaller, what it does on the board. */
export function Story({ line, at, quiet = false, onShow, children }: {
  line: api.CourseLine
  at: number
  /** Something already played, rather than the move to think about now. */
  quiet?: boolean
  /** Put its position on the board. */
  onShow?: () => void
  children?: ReactNode
}) {
  const [idea, note] = [line.ideas[at], line.notes[at]]
  return (
    <div className={`courses-story ${quiet ? 'quiet' : ''}`}>
      <strong className="courses-story-move">
        {children}
        {onShow
          ? <button type="button" title="Show it on the board" onClick={onShow}>{label(at, line.sans[at])}</button>
          : label(at, line.sans[at])}
        {line.traps.includes(at) && <Chip tone="bad">A mistake</Chip>}
      </strong>
      {idea && <p>{idea}</p>}
      {note && <p className={idea ? 'courses-note' : ''}>{note}</p>}
    </div>
  )
}

interface PanelProps {
  course: api.Course
  line: api.CourseLine
  run: ReturnType<typeof useRun>
  them: string
}

function Learning({ course, line, run, them }: PanelProps) {
  const { at, status, skip } = run
  const theirs = at - 1 >= 0 && !isMine(course, at - 1) ? at - 1 : null
  if (status === 'playing') {
    return (
      <>
        <p className="courses-prompt">{them} is about to reply…</p>
        {at > 0 && <Story line={line} at={at - 1} quiet><Icon name="check" /> </Story>}
      </>
    )
  }
  return (
    <>
      {theirs !== null && theirs >= skip - 1 && (line.ideas[theirs] || line.traps.includes(theirs) || theirs === skip) && (
        <Story line={line} at={theirs} quiet>{them} plays </Story>
      )}
      <div className="courses-yours">
        <span className="courses-kicker">{status === 'wrong' ? 'Not that one. Follow the arrow' : 'Your move'}</span>
        <Story line={line} at={at} />
      </div>
    </>
  )
}

function Remembering({ course, line, run, them }: PanelProps) {
  const { at, status, missed, right, wrong, shown, hinted } = run
  const theirs = at > 0 && !isMine(course, at - 1) ? label(at - 1, line.sans[at - 1]) : null
  const grade = wrong?.grade
  return (
    <>
      {status === 'playing' ? (
        <p className="courses-prompt">{them} is about to reply…</p>
      ) : shown ? (
        <div className="courses-yours">
          <span className="courses-kicker">Follow the arrow</span>
          <Story line={line} at={at} />
        </div>
      ) : status === 'wrong' ? (
        <Callout tone="bad" title={`${wrong?.san} isn't the move here`}>
          <p>
            {!grade
              ? 'Have another go.'
              : GOOD_GRADES.has(grade.classification)
                ? `That's a good move too, but this course has another plan. ${missed.includes(at) ? '' : "It doesn't count against you. "}Have another go.`
                : `${grade.message ?? "It's not as good as it looks."} Have another go.`}
          </p>
        </Callout>
      ) : hinted ? (
        <p className="courses-prompt">It's the piece that's lit up. Where does it go?</p>
      ) : (
        <p className="courses-prompt">
          {theirs ? <>{them} played <strong>{theirs}</strong>. What's your move?</> : "You're White. How do you start?"}
        </p>
      )}
      {right && !shown && status !== 'wrong' && (
        <Story line={line} at={right.at} quiet>
          <Icon name="check" /> {right.helped ? 'There it is:' : `${REACTIONS[right.at % REACTIONS.length]}:`}{' '}
        </Story>
      )}
    </>
  )
}

function Done({ course, line, mode, run, onStep, caughtUp, stuck, children }: Omit<PanelProps, 'them'> & {
  mode: Mode
  /** Put the position after this many moves on the board. */
  onStep: (ply: number) => void
  /** That was the last line due, in any course. */
  caughtUp: boolean
  /** Why what's due next isn't known. */
  stuck: string | null
  children: ReactNode
}) {
  const { missed, recorded, unsaved } = run
  const clean = missed.length === 0
  const today = learnedToday(course)
  const left = newLines(course).length
  return (
    <>
      <div className={`courses-result ${mode === 'learn' || clean ? 'good' : ''}`}>
        <Icon name={mode === 'learn' ? 'book' : clean ? 'star' : 'refresh'} size={28} />
        <div>
          <h2>
            {mode === 'learn' ? "That's the line" : clean ? 'All from memory' : `${count(missed.length, 'move')} to go over`}
          </h2>
          <p>
            {unsaved
              ? `This run couldn't be saved. ${unsaved}`
              : mode === 'learn'
                ? 'Play it once on your own while it\'s fresh. That\'s what makes it stick.'
                : !recorded
                  ? 'Saving…'
                  : recorded.counted
                    ? clean
                      ? `You'll see it again ${fromNow(recorded.line.due)}.`
                      : `No harm done. It comes back ${fromNow(recorded.line.due)}, and it'll be easier.`
                    : `Just for practice, so its next review is still ${fromNow(recorded.line.due)}.`}
          </p>
        </div>
      </div>
      {stuck && recorded && (
        <Callout tone="bad" title="Couldn't see what's due next">
          <p>This line is saved. {stuck}</p>
        </Callout>
      )}
      {caughtUp && (
        <Callout tone="good" title="You're all caught up">
          <p>That was the last line due.</p>
        </Callout>
      )}
      {mode === 'review' && recorded?.counted && left === 0 && line.progress?.reviews === 1 && (
        <Callout tone="good" title={`You've learned the whole course: ${count(course.lines.length, 'line')}`}>
          <p>From here it's a quick review now and then. Each line comes back less and less often.</p>
        </Callout>
      )}
      {mode === 'review' && !caughtUp && left > 0 && today >= PLENTY && (
        <Callout tone="accent" title={`${today} new lines today`}>
          <p>That's plenty. They'll stick better after a night's sleep, so this is a good place to stop.</p>
        </Callout>
      )}
      {missed.map((i) => <Story key={i} line={line} at={i} quiet onShow={() => onStep(i + 1)} />)}
      <Callout tone="info" title="What to do from here">
        <p>{line.closing}</p>
      </Callout>
      {children}
      <details className="courses-recap">
        <summary>The line, move by move</summary>
        {line.sans.map((_, i) => ((isMine(course, i) || line.ideas[i]) && i >= 2 ? <Story key={i} line={line} at={i} quiet onShow={() => onStep(i + 1)} /> : null))}
      </details>
    </>
  )
}
