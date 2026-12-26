import { navigate } from '../../router'
import { fromNow } from '../../time'
import { Button, Card, Chip, Icon, Page, Ring, Section } from '../../ui'
import type { Course, CourseLine } from './api'
import { branch, count, dueLines, isDue, MASTERED, movesFrom, newLines, runAddress } from './lines'
import { MiniBoard } from './MiniBoard'
import { useKeys } from './useKeys'

const A_DAY = 2 // new lines

/** A course: its plan, the one thing to do next, and every line with how well it's known. */
export function CoursePage({ course }: { course: Course }) {
  const due = dueLines(course)
  const fresh = newLines(course)
  const { summary } = course
  const next = due[0] ?? fresh[0]
  const soonest = course.lines.flatMap((l) => (l.progress ? [l.progress.due] : [])).sort()[0]
  const nextTo = next && runAddress(course.id, next.id, due.length ? 'review' : 'learn')
  // On a page that scrolls, Space scrolls it.
  useKeys(null, nextTo ? { Enter: () => navigate(nextTo) } : {})
  const days = Math.ceil(fresh.length / A_DAY)
  return (
    <Page title={course.name} intro={course.description} back={{ to: '/learn/courses', label: 'Courses' }}>
      <Card className="courses-hero">
        <MiniBoard moves={course.position} side={course.side} />
        <div className="courses-hero-text">
          <h2>The plan</h2>
          <p>{course.plan}</p>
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
                  ? `${fresh[0].title}. ${days <= 1 ? 'Nearly there.' : `At ${A_DAY} new lines a day, you'd finish in ${days} days.`}`
                  : `You know the whole course. The next review is ${soonest ? fromNow(soonest) : 'not set'}.`}
            </span>
          </div>
        </div>
        <Ring value={summary.learned / summary.total} size={92}>{summary.learned}/{summary.total}</Ring>
      </Card>
      {course.chapters.map((title, i) => {
        const lines = course.lines.filter((l) => l.chapter === i)
        return (
          <Section key={title} title={title} aside={<span className="muted">{lines.filter((l) => l.progress).length} of {lines.length}</span>}>
            <p className="courses-chapter-intro">{course.intros[i]}</p>
            <ol className="courses-lines">
              {lines.map((l) => <LineRow key={l.id} course={course} line={l} next={l === next} />)}
            </ol>
          </Section>
        )
      })}
    </Page>
  )
}

function LineRow({ course, line, next }: { course: Course; line: CourseLine; next: boolean }) {
  const p = line.progress
  const due = isDue(line)
  const mastered = !due && p !== null && p.streak >= MASTERED
  return (
    <li className="courses-line-item">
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
        <Button
          variant="quiet" icon="eye" title="Go through it with the moves shown" aria-label={`Go through "${line.title}" with the moves shown`}
          to={runAddress(course.id, line.id, 'learn')}
        />
      )}
    </li>
  )
}
