import { useCallback, useEffect, useState } from 'react'
import { useRoute } from '../../router'
import { Button, Empty, Failed, Loading, Page } from '../../ui'
import * as api from './api'
import { CoursePage } from './CoursePage'
import './courses.css'
import { Library } from './Library'
import { Run } from './Run'

/** Opening courses: /learn/courses is all of them, /learn/courses/<id> is one, and ?line=<id> is a line of it on the
 * board (&mode=learn or review; by default a new line is learned and a known one played from memory). */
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
  const tryLoading = () => {
    setError(null)
    load().catch((e: Error) => setError(e.message))
  }
  useEffect(tryLoading, [id])

  const back = { to: '/learn/courses', label: 'Courses' }
  if (!course) return <Page title="Course" back={back}>{error ? <Failed error={error} onRetry={tryLoading} /> : <Loading />}</Page>

  const wanted = query.get('line')
  if (!wanted) return <CoursePage course={course} />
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
      key={`${line.id} ${asked ?? 'open'} ${round}`} mode={mode} course={course} line={line} everything={query.has('everything')}
      reload={load} again={() => setRound((n) => n + 1)}
    />
  )
}

/** Holds a run's way of going for as long as it's up: learning a line gives it progress, which shouldn't turn the run
 * into a review half way. */
function OnTheBoard({ mode: asked, ...rest }: Parameters<typeof Run>[0]) {
  const [mode] = useState(asked)
  return <Run mode={mode} {...rest} />
}
