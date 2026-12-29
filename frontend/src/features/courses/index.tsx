import { useCallback, useEffect, useState } from 'react'
import { useRoute } from '../../router'
import { Button, Empty, Failed, Loading, Page } from '../../ui'
import * as api from './api'
import { CoursePage } from './CoursePage'
import './courses.css'
import { Library } from './Library'
import { queueFrom } from './lines'
import { Quiz } from './Quiz'
import { Run } from './Run'

/** Opening courses: /learn/courses is all of them, /learn/courses/<id> is one, and ?line=<id> is a line of it on the
 * board (&mode=learn or review; by default a new line is learned and a known one played from memory). What the session
 * goes on to is in the address too (see Queue in lines.ts), and &finished=<moves> is a line already done, to look at.
 * ?quiz is the quick quiz on the lines learned so far. */
export default function CoursesPage() {
  const id = useRoute().parts[2]
  return id ? <CourseById key={id} id={id} /> : <Library />
}

function CourseById({ id }: { id: string }) {
  const { query } = useRoute()
  const [course, setCourse] = useState<api.Course | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [round, setRound] = useState(0) // running the same line again starts it afresh
  const load = useCallback(async () => {
    const found = await api.get(id)
    setCourse(found)
  }, [id])
  /** A run was saved. The page has it at once, and the rest is asked for again; if that fails, nothing is lost. */
  const recorded = (lid: string, progress: api.LineProgress) => {
    setCourse((c) => {
      if (!c) return c
      const lines = c.lines.map((l) => (l.id === lid ? { ...l, progress } : l))
      return { ...c, lines, summary: { ...c.summary, learned: lines.filter((l) => l.progress).length } }
    })
    load().catch(() => {})
  }
  /** Lines were put back to new. */
  const forgotten = (lids: string[], summary: api.Counts) =>
    setCourse((c) => c && { ...c, summary, lines: c.lines.map((l) => (lids.includes(l.id) ? { ...l, progress: null } : l)) })
  const tryLoading = () => {
    setError(null)
    load().catch((e: Error) => setError(e.message))
  }
  useEffect(tryLoading, [id])

  const back = { to: '/learn/courses', label: 'Courses' }
  if (!course) return <Page title="Course" back={back}>{error ? <Failed error={error} onRetry={tryLoading} /> : <Loading />}</Page>

  const wanted = query.get('line')
  if (!wanted && query.has('quiz')) return <Quiz course={course} />
  if (!wanted) return <CoursePage course={course} forgotten={forgotten} />
  const line = course.lines.find((l) => l.id === wanted)
  if (!line) {
    return (
      <Page title={course.name} back={{ to: `/learn/courses/${id}`, label: 'Course' }}>
        <Empty icon="book" title="That line isn't in the course" action={<Button variant="primary" to={`/learn/courses/${id}`}>See the course</Button>}>
          The course may have changed since the link was made. Your progress is still here.
        </Empty>
      </Page>
    )
  }
  const asked = query.get('mode')
  // A line has to be learned before it can be played from memory.
  const mode = line.progress && asked !== 'learn' ? 'review' : 'learn'
  return (
    <OnTheBoard
      key={`${line.id} ${asked ?? 'open'} ${round}`} mode={mode} course={course} line={line} queue={queueFrom(query)}
      finished={query.has('finished') ? Number(query.get('finished')) : null}
      onRecorded={(progress) => recorded(line.id, progress)} afresh={() => setRound((n) => n + 1)}
    />
  )
}

/** Holds a run's way of going for as long as it's up: learning a line gives it progress, which shouldn't turn the run
 * into a review half way. */
function OnTheBoard({ mode: asked, ...rest }: Parameters<typeof Run>[0]) {
  const [mode] = useState(asked)
  return <Run mode={mode} {...rest} />
}
