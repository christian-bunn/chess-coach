import { useEffect, useState } from 'react'
import { useApp } from '../../state'
import { fromNow } from '../../time'
import { Button, Callout, Card, Chip, Failed, Loading, Page, ProgressBar, Section } from '../../ui'
import { sans } from '../../board/game'
import * as api from './api'
import { count, movesFrom, runAddress } from './lines'
import { MiniBoard } from './MiniBoard'

/** All the courses: the ones under way first, and where to start if there are none. */
export function Library() {
  const { offline } = useApp()
  const [found, setFound] = useState<{ courses: api.CourseInfo[]; next: api.NextLine | null; due: api.NextLine[] } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => {
    setError(null)
    Promise.all([api.list(), api.next()]).then(([courses, next]) => setFound({ courses, ...next }), (e: Error) => setError(e.message))
  }
  useEffect(load, [offline])

  const back = { to: '/learn', label: 'Learn' }
  if (!found) {
    return (
      <Page title="Opening courses" back={back}>
        {error ? <Failed error={error} onRetry={load} /> : <Loading />}
      </Page>
    )
  }
  const { courses, next, due } = found
  const underWay = courses.filter((c) => c.learned > 0)
  const soonest = underWay.flatMap((c) => c.next_due ?? []).sort()[0]
  const start = underWay.length === 0 ? courses[0] : null
  const rest = courses.filter((c) => c.learned === 0 && c !== start)
  const groups = [
    { title: 'With the white pieces', courses: rest.filter((c) => c.side === 'white') },
    { title: 'With the black pieces', courses: rest.filter((c) => c.side === 'black') },
  ].filter((g) => g.courses.length > 0)
  return (
    <Page
      title="Opening courses" back={back}
      intro="Short courses on the lines you'll really meet, with the plan behind every move. A couple of new lines a day is plenty."
    >
      {due.length > 0 ? (
        <div className="courses-due">
          <div>
            <strong>{count(due.length, 'line')} to review</strong>
            <p className="muted">Playing them again just as they're fading is what makes them stick.</p>
          </div>
          <Button variant="primary" size="large" icon="start" to={runAddress(due[0].course, due[0].line, 'review', { everything: true })}>
            Review {due.length === 1 ? 'it' : 'them all'}
          </Button>
        </div>
      ) : underWay.length > 0 && (
        <div className="courses-due">
          <div>
            <strong>Nothing to review</strong>
            <p className="muted">
              {soonest && `The next review is ${fromNow(soonest)}. `}
              {next ? `Next: learn ${next.title}${underWay.length > 1 || next.kind === 'start' ? ` (${next.name})` : ''}.` : 'You know every line there is.'}
            </p>
          </div>
          {next && <Button variant="primary" size="large" icon="start" to={runAddress(next.course, next.line, 'learn')}>Learn it</Button>}
        </div>
      )}
      {start && (
        <Section title="Start here">
          <CourseCard course={start} big />
        </Section>
      )}
      {underWay.length > 0 && (
        <Section title="Your courses">
          <div className="courses-list">{underWay.map((c) => <CourseCard key={c.id} course={c} big />)}</div>
        </Section>
      )}
      {groups.map((g) => (
        <Section key={g.title} title={g.title}>
          <div className="courses-list">{g.courses.map((c) => <CourseCard key={c.id} course={c} />)}</div>
        </Section>
      ))}
      {courses.length === 0 && <Callout title="There are no courses here">They belong in backend/data/courses.</Callout>}
    </Page>
  )
}

function CourseCard({ course: c, big = false }: { course: api.CourseInfo; big?: boolean }) {
  const finished = c.learned === c.total
  return (
    <Card to={`/learn/courses/${c.id}`} className={`courses-card ${big ? 'big' : ''}`} label={c.name}>
      <MiniBoard moves={c.position} side={c.side} />
      <div className="courses-card-text">
        <h3>{c.name}</h3>
        <span className="courses-card-moves">{movesFrom(sans(c.position), 0)}</span>
        <p>{big && c.learned === 0 ? c.description : c.suits}</p>
        <div className="courses-card-foot">
          {c.learned > 0 ? (
            <>
              <ProgressBar value={c.learned / c.total} label={`${c.learned} of ${c.total} lines learned`} tone={finished ? 'good' : 'accent'} />
              <span>{finished ? `All ${c.total} lines learned` : `${c.learned} of ${c.total} lines learned`}</span>
              {c.due > 0 && <Chip tone="accent">{c.due} to review</Chip>}
            </>
          ) : (
            <span>{count(c.total, 'short line')} · as {c.side === 'white' ? 'White' : 'Black'}</span>
          )}
        </div>
      </div>
    </Card>
  )
}
