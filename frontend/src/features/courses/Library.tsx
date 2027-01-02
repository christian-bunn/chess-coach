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
  const rest = courses.filter((c) => c.learned === 0)
  // A course for Black is an answer to White's first move.
  const against = (first: string) => rest.filter((c) => c.side === 'black' && c.position[0] === first)
  const groups = [
    { title: 'With the white pieces', courses: rest.filter((c) => c.side === 'white') },
    { title: 'With Black, against 1.e4', courses: against('e2e4') },
    { title: 'With Black, against 1.d4', courses: against('d2d4') },
    { title: 'With Black, against the rest', courses: rest.filter((c) => c.side === 'black' && !['e2e4', 'd2d4'].includes(c.position[0])) },
  ].filter((g) => g.courses.length > 0)
  // The courses come in the order to recommend them, so a group's first is the one to suggest, unless the student
  // already has one of its kind.
  const kind = (c: api.CourseInfo) => (c.side === 'white' ? 'white' : c.position[0])
  const suggested = new Set(groups.flatMap((g) => (underWay.some((c) => kind(c) === kind(g.courses[0])) ? [] : [g.courses[0].id])))
  // What a full set still lacks, for the line about it.
  const has = (wanted: string) => underWay.some((c) => kind(c) === wanted)
  const missing = [!has('white') && 'one for White', !has('e2e4') && 'an answer to 1.e4', !has('d2d4') && 'an answer to 1.d4']
    .filter((m): m is string => !!m)
  const stillToPick = missing.length > 1 ? `${missing.slice(0, -1).join(', ')} and ${missing.at(-1)}` : missing[0]
  return (
    <Page
      title="Opening courses" back={back}
      intro="Lines you'll really meet, and the plan behind every move. A couple of new ones a day is plenty."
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
      {underWay.length > 0 && (
        <Section title="Your courses">
          <div className="courses-list as-rows">{underWay.map((c) => <CourseCard key={c.id} course={c} big />)}</div>
        </Section>
      )}
      {missing.length > 0 && rest.length > 0 && (
        <p className="courses-set muted">
          {underWay.length === 0
            ? 'A full set is three courses: one for White, an answer to 1.e4 and an answer to 1.d4. Start with whichever you like the look of, and add the others when it\'s going well.'
            : `A full set is one course for White, an answer to 1.e4 and an answer to 1.d4. Still to pick: ${stillToPick}.`}
        </p>
      )}
      {groups.map((g) => (
        <Section key={g.title} title={g.title}>
          <div className="courses-list as-rows">{g.courses.map((c) => <CourseCard key={c.id} course={c} suggested={suggested.has(c.id)} />)}</div>
        </Section>
      ))}
      {courses.length === 0 && <Callout title="There are no courses here">They belong in backend/data/courses.</Callout>}
    </Page>
  )
}

function CourseCard({ course: c, big = false, suggested = false }: { course: api.CourseInfo; big?: boolean; suggested?: boolean }) {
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
              <span>{finished ? `All ${c.total}` : `${c.learned} of ${c.total}`}<span className="courses-wide"> lines learned</span></span>
              {c.due > 0 && <Chip tone="accent">{c.due} to review</Chip>}
            </>
          ) : (
            <>
              <span>{c.total}<span className="courses-wide"> short</span> {c.total === 1 ? 'line' : 'lines'}<span className="courses-wide"> · as {c.side === 'white' ? 'White' : 'Black'}</span></span>
              {suggested && <span className="courses-card-first"><Chip tone="accent">A good first one</Chip></span>}
            </>
          )}
        </div>
      </div>
    </Card>
  )
}
