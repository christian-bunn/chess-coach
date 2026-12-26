import { useEffect, useState, type ReactNode } from 'react'
import { BEST_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { GOOD_GRADES } from '../../board/grades'
import { navigate } from '../../router'
import { useApp } from '../../state'
import { fromNow } from '../../time'
import { Button, Callout, Chip, Icon, ProgressBar } from '../../ui'
import * as api from './api'
import { count, dueLines, isMine, label, learnedToday, newLines, runAddress, type Mode } from './lines'
import { Moves } from './Moves'
import { useKeys } from './useKeys'
import { useRun } from './useRun'

const PLENTY = 3 // new lines in a day, before it's worth stopping to let them sink in
const REACTIONS = ['Yes', "That's it", 'Right', 'Good', 'Exactly']

/** A line on the board: learning it with its moves shown, or playing it from memory. */
export function Run({ course, line, mode, everything, reload, again }: {
  course: api.Course
  line: api.CourseLine
  mode: Mode
  /** Going through everything that's due, in any course. */
  everything: boolean
  reload: () => Promise<void>
  /** Run it once more, from the start. */
  again: () => void
}) {
  const { playFrom } = useApp()
  const run = useRun(course, line, mode, reload)
  const { at, status } = run
  const [look, setLook] = useState<number | null>(null) // a position picked from the finished line
  const [more, setMore] = useState<api.NextLine | null | undefined>(undefined)
  const home = `/learn/courses/${course.id}`
  const done = status === 'done'
  const yourTurn = status === 'thinking' || status === 'wrong'
  const them = course.side === 'white' ? 'Black' : 'White'
  const onBoard = look ?? at

  // What follows: another line that's due, or else a new one.
  useEffect(() => {
    if (!run.recorded || mode === 'learn') return
    if (everything) {
      api.next().then((found) => setMore(found.due[0] ?? null), () => setMore(null))
      return
    }
    const due = dueLines(course).find((l) => l.id !== line.id)
    const fresh = newLines(course)[0]
    const found = due ?? fresh
    setMore(found ? { kind: due ? 'review' : 'learn', course: course.id, name: course.name, line: found.id, title: found.title } : null)
  }, [run.recorded])

  const goTo = (to: api.NextLine) =>
    navigate(runAddress(to.course, to.line, to.kind === 'review' ? 'review' : 'learn', everything), { replace: true })
  const fromMemory = () => navigate(runAddress(course.id, line.id, 'review', everything), { replace: true })

  const primary: { text: string; go: () => void } | null =
    status === 'intro'
      ? { text: 'Start', go: run.begin }
      : status === 'wrong' && mode === 'review' && !run.shown
        ? { text: 'Show me', go: run.show }
        : done && run.unsaved
          ? { text: 'Try saving again', go: () => void run.record() }
          : !done || !run.recorded
            ? null
            : mode === 'learn'
              ? { text: 'Play it from memory', go: fromMemory }
              : more
                ? { text: more.kind === 'review' ? 'Next line to review' : `Learn: ${more.title}`, go: () => goTo(more) }
                : more === null
                  ? { text: everything ? 'All courses' : 'Back to the course', go: () => navigate(everything ? '/learn/courses' : home) }
                  : null
  useKeys(primary?.go ?? null, {
    ...(yourTurn && mode === 'review' && !run.shown && { h: run.show }),
    ...(done && {
      ArrowLeft: () => setLook(Math.max(0, onBoard - 1)),
      ArrowRight: () => setLook(Math.min(line.moves.length, onBoard + 1)),
    }),
  })

  const last = line.moves[onBoard - 1]
  const target = yourTurn && run.shown ? squaresOf(line.moves[at]) : null
  return (
    <BoardStage
      // From memory, the line's name would give the game away.
      title={mode === 'review' && !done ? course.name : line.title}
      meta={mode === 'review' && !done ? null : <span>{course.name}</span>}
      back={{ to: home, label: 'Course' }}
      taken={false}
      board={{
        game: gameFrom(line.moves.slice(0, onBoard)), orientation: course.side, userColor: course.side === 'white' ? 'w' : 'b',
        interactive: yourTurn, lastMove: last ? squaresOf(last) : null, badge: null,
        arrows: target ? [{ startSquare: target.from, endSquare: target.to, color: BEST_ARROW }] : [],
        marks: status === 'wrong' && run.wrong ? { [run.wrong.uci.slice(2, 4)]: 'bad' } : undefined,
        onMove: run.move, animate: look === null,
      }}
    >
      <div className="courses-run">
        <header className="courses-run-head">
          <Chip tone={mode === 'learn' ? 'accent' : 'info'}>{mode === 'learn' ? 'Learning' : 'From memory'}</Chip>
          <ProgressBar value={at / line.moves.length} label="How far through the line" tone={done ? 'good' : 'accent'} />
        </header>
        <div className="courses-run-body">
          {status === 'intro' ? (
            <Intro title={course.chapters[line.chapter]} text={course.intros[line.chapter]} />
          ) : done ? (
            <Done course={course} line={line} mode={mode} run={run} caughtUp={everything && more === null}>
              <div className="courses-actions">
                {primary && <Button variant="primary" size="large" icon="forward" onClick={primary.go}>{primary.text}</Button>}
                {!gameFrom(line.moves).isGameOver() && (
                  <Button icon="pawn" onClick={() => playFrom({ moves: line.moves, side: course.side, name: course.name, back: home })}>
                    Play on from here
                  </Button>
                )}
                {mode === 'review' && <Button icon="refresh" onClick={again}>Again</Button>}
                {mode === 'review' && run.missed.length > 0 && (
                  <Button icon="eye" onClick={() => navigate(runAddress(course.id, line.id, 'learn', everything), { replace: true })}>
                    See the moves again
                  </Button>
                )}
              </div>
              <Moves course={course} line={line} upTo={at} shown={onBoard} onPick={setLook} />
            </Done>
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
            {primary && (
              <Button variant="primary" icon={status === 'intro' ? 'start' : 'eye'} onClick={primary.go}>{primary.text}</Button>
            )}
            {yourTurn && mode === 'review' && !run.shown && status !== 'wrong' && (
              <Button icon="bulb" onClick={run.show} title="Draw the move on the board (H). It counts as one to go over.">
                Show me
              </Button>
            )}
            {at > 0 && <Moves course={course} line={line} upTo={at} />}
          </footer>
        )}
      </div>
    </BoardStage>
  )
}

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
function Story({ line, at, quiet = false, children }: {
  line: api.CourseLine
  at: number
  /** Something already played, rather than the move to think about now. */
  quiet?: boolean
  children?: ReactNode
}) {
  const [idea, note] = [line.ideas[at], line.notes[at]]
  return (
    <div className={`courses-story ${quiet ? 'quiet' : ''}`}>
      <strong className="courses-story-move">
        {children}
        {label(at, line.sans[at])}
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
  const { at, status, right, wrong, shown } = run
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
                ? "That's a good move too, but this course has another plan. Have another go."
                : `${grade.message ?? "It's not as good as it looks."} Have another go.`}
          </p>
        </Callout>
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

function Done({ course, line, mode, run, caughtUp, children }: Omit<PanelProps, 'them'> & {
  mode: Mode
  /** That was the last line due, in any course. */
  caughtUp: boolean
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
      {missed.map((i) => <Story key={i} line={line} at={i} quiet />)}
      <Callout tone="info" title="What to do from here">
        <p>{line.closing}</p>
      </Callout>
      {children}
      <details className="courses-recap">
        <summary>The line, move by move</summary>
        {line.sans.map((_, i) => ((isMine(course, i) || line.ideas[i]) && i >= 2 ? <Story key={i} line={line} at={i} quiet /> : null))}
      </details>
    </>
  )
}
