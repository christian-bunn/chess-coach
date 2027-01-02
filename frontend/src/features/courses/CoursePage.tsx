import { useState } from 'react'
import { navigate } from '../../router'
import { useApp } from '../../state'
import { fromNow } from '../../time'
import { Button, Card, Chip, Icon, Page, ProgressBar, Ring, Section } from '../../ui'
import * as api from './api'
import { branch, count, dueLines, isDue, MASTERED, movesFrom, newLines, runAddress } from './lines'
import { MiniBoard } from './MiniBoard'
import { useKeys } from './useKeys'
import { forgetRun } from './useRun'

const A_DAY = 2 // new lines

/** A course: its plan, the one thing to do next, and every line with how well it's known. */
export function CoursePage({ course, forgotten }: {
  course: api.Course
  /** Lines (by id) were put back to new. */
  forgotten: (lines: string[], summary: api.Counts) => void
}) {
  const { playFrom } = useApp()
  const due = dueLines(course)
  const fresh = newLines(course)
  const { summary } = course
  const next = due[0] ?? fresh[0]
  const soonest = course.lines.flatMap((l) => (l.progress ? [l.progress.due] : [])).sort()[0]
  const nextTo = next && runAddress(course.id, next.id, due.length ? 'review' : 'learn')
  // On a page that scrolls, Space scrolls it.
  useKeys(null, nextTo ? { Enter: () => navigate(nextTo) } : {})
  const days = Math.ceil(fresh.length / A_DAY)
  const learned = course.lines.filter((l) => l.progress)
  const putBack = async (lines: api.CourseLine[], forget: () => Promise<{ summary: api.Counts }>) => {
    const { summary } = await forget()
    for (const l of lines) forgetRun(course.id, l.id) // a run left half way is of a line they no longer know
    forgotten(lines.map((l) => l.id), summary)
  }
  return (
    <Page title={course.name} intro={course.description} back={{ to: '/learn/courses', label: 'Courses' }}>
      <Card className="courses-hero">
        <MiniBoard moves={course.position} side={course.side} />
        {/* On a phone: how far they are, beside the board, in place of the ring. */}
        <div className="courses-hero-known">
          <span>As {course.side === 'white' ? 'White' : 'Black'}</span>
          <strong>{summary.learned} of {summary.total} lines learned</strong>
          <ProgressBar value={summary.learned / summary.total} label="Lines learned" tone={summary.learned === summary.total ? 'good' : 'accent'} />
        </div>
        <div className="courses-hero-text">
          <h2>The plan</h2>
          <p>{course.plan}</p>
          {/* The library says who a course is for, except on a phone, where its list has no room to. */}
          <p className="courses-suits">For: {course.suits[0].toLowerCase() + course.suits.slice(1)}</p>
          <div className="courses-actions">
            {next ? (
              <Button variant="primary" size="large" icon="start" to={nextTo}>
                {due.length > 0 ? `Review ${count(due.length, 'line')}` : summary.learned === 0 ? 'Learn the first line' : 'Learn the next line'}
              </Button>
            ) : (
              <Button variant="primary" size="large" icon="book" to="/learn/courses">Pick another course</Button>
            )}
            <span className="muted">
              {due.length > 0
                ? fresh.length > 0 && `Then ${count(fresh.length, 'new line')} to go.`
                : fresh.length > 0
                  ? `${fresh[0].title}. ${days <= 1 ? 'Nearly there.' : `At ${A_DAY} new lines a day, you'd finish in ${days} days.`}${soonest ? ` The next review is ${fromNow(soonest)}.` : ''}`
                  : `You know the whole course. The next review is ${soonest ? fromNow(soonest) : 'not set'}.`}
            </span>
          </div>
          <div className="courses-actions courses-more">
            {learned.length > 0 && (
              <Button
                icon="bolt" to={`/learn/courses/${course.id}?quiz`}
                title="Ten positions from the lines you've learned, one move each. It doesn't change when they come back"
              >
                Quick quiz
              </Button>
            )}
            {learned.length > 1 && (
              <Button
                icon="refresh" to={runAddress(course.id, learned[0].id, 'review', { lines: learned.slice(1).map((l) => l.id) })}
                title="Play every line you've learned from memory, due or not"
              >
                Practise all {learned.length}
              </Button>
            )}
            <Button
              icon="pawn"
              title="A game from this position. The bot answers the way your real opponents did in the games you’ve brought in, as often as they did"
              onClick={() => playFrom({ moves: course.position, side: course.side, name: course.name, back: `/learn/courses/${course.id}`, faced: true })}
            >
              Play it against what you face
            </Button>
          </div>
        </div>
        <Ring value={summary.learned / summary.total} size={92}>{summary.learned}/{summary.total}</Ring>
      </Card>
      {course.chapters.map((title, i) => {
        const lines = course.lines.filter((l) => l.chapter === i)
        const known = lines.filter((l) => l.progress).map((l) => l.id)
        return (
          <Section key={title} title={title} aside={
            <span className="courses-chapter-aside">
              {known.length > 0 && (
                <Button
                  size="small" icon="refresh" to={runAddress(course.id, known[0], 'review', { lines: known.slice(1) })}
                  title="Play the lines you've learned here from memory, due or not" aria-label="Practise this chapter"
                >
                  <span>Practise<span className="courses-wide"> this chapter</span></span>
                </Button>
              )}
              <span className="muted">{known.length} of {lines.length}</span>
            </span>
          }>
            <p className="courses-chapter-intro">{course.intros[i]}</p>
            <ol className="courses-lines">
              {lines.map((l) => <LineRow key={l.id} course={course} line={l} next={l === next} putBack={() => putBack([l], () => api.forget(course.id, l.id))} />)}
            </ol>
          </Section>
        )
      })}
      {learned.length > 0 && (
        <div className="courses-reset">
          <PutBack
            what="Put the whole course back to new"
            question={`Put ${learned.length === 1 ? 'the line' : `all ${learned.length} lines`} you've learned here back to new?`}
            onYes={() => putBack(learned, () => api.forgetAll(course.id))}
          >
            Start the course over
          </PutBack>
        </div>
      )}
    </Page>
  )
}

/** Forgetting what's been learned, asked about first. With nothing inside, the button is only its icon. */
function PutBack({ what, question, onYes, children }: {
  what: string
  question: string
  onYes: () => Promise<void>
  children?: string
}) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!asking) return <Button variant="quiet" icon="trash" title={what} aria-label={what} onClick={() => setAsking(true)}>{children}</Button>
  const yes = () => {
    setBusy(true)
    setError(null)
    onYes().then(() => setAsking(false), (e: Error) => setError(e.message)).finally(() => setBusy(false))
  }
  return (
    <div className="courses-ask" role="group" aria-label={question}>
      <span>{error ?? question}</span>
      <Button variant="danger" size="small" disabled={busy} onClick={yes}>{error ? 'Try again' : 'Yes, start over'}</Button>
      <Button size="small" autoFocus disabled={busy} onClick={() => setAsking(false)}>Keep it</Button>
    </div>
  )
}

function LineRow({ course, line, next, putBack }: {
  course: api.Course
  line: api.CourseLine
  next: boolean
  putBack: () => Promise<void>
}) {
  const p = line.progress
  const due = isDue(line)
  const mastered = !due && p !== null && p.streak >= MASTERED
  return (
    <li className={`courses-line-item ${p ? 'started' : ''}`}>
      <button
        type="button" className={`courses-line ${next ? 'next' : ''}`}
        onClick={() => navigate(runAddress(course.id, line.id, p ? 'review' : 'learn'))}
      >
        <span className={`courses-line-state ${p ? (due ? 'due' : 'known') : ''}`}>
          <Icon name={mastered ? 'star' : due ? 'refresh' : p ? 'check' : 'plus'} size={18} />
        </span>
        <span className="courses-line-text">
          <strong>{line.title}</strong>
          <span>{movesFrom(line.sans, branch(course, line))}</span>
        </span>
        <span className="courses-line-when">
          {due ? <Chip tone="accent">Review now</Chip> : mastered ? 'You know this one' : p ? `Back ${fromNow(p.due)}` : next ? 'Up next' : 'New'}
        </span>
      </button>
      {p && (
        <>
          <Button
            variant="quiet" icon="eye" title="Go through it with the moves shown" aria-label={`Go through "${line.title}" with the moves shown`}
            to={runAddress(course.id, line.id, 'learn')}
          />
          <PutBack what={`Put "${line.title}" back to new`} question="Put this line back to new?" onYes={putBack} />
        </>
      )}
    </li>
  )
}
