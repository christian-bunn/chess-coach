import { Link, useRoute } from '../../router'
import { Button, Failed, Icon, Loading, Page, ProgressBar } from '../../ui'
import { lessonsApi, type LessonCard } from './api'
import './lessons.css'
import { LessonPage } from './Player'
import { firstSentence } from './sentence'
import { useFetched } from './useFetched'

/** /learn/basics: every lesson, in order. /learn/basics/<lesson>: one of them. */
export default function LessonsPage() {
  const { parts } = useRoute()
  return parts[2] ? <LessonPage key={parts[2]} id={parts[2]} /> : <Path />
}

function Path() {
  const { value: path, error, again } = useFetched(lessonsApi.path, '')
  const next = path?.lessons.find((l) => l.id === path.next) ?? null
  const done = path?.lessons.filter((l) => l.progress.finished).length ?? 0
  const parts = [...new Set(path?.lessons.map((l) => l.part))]
  return (
    <Page
      title="Fundamentals" back={{ to: '/learn', label: 'Learn' }}
      intro="What really wins and loses games, a few minutes at a time, mostly by doing."
    >
      {error && <Failed error={error} onRetry={again} />}
      {!path && !error && <Loading />}
      {path && (
        <>
          <div className="card lessons-next">
            <div>
              {next ? (
                <>
                  <p className="muted">{next.progress.step > 0 ? 'Where you left off' : done ? 'Next up' : 'Start here'}</p>
                  <h2>{next.title}</h2>
                  <p className="muted">{next.why}</p>
                </>
              ) : (
                <>
                  <h2>All of them done</h2>
                  <p className="muted">Go back to any lesson for a refresher. Puzzles and your own games keep the ideas sharp from here.</p>
                </>
              )}
            </div>
            {next
              ? <Button variant="primary" size="large" to={`/learn/basics/${next.id}`}>{next.progress.step > 0 ? 'Go on' : 'Start'}</Button>
              : <Button variant="primary" size="large" to="/tactics">Practise tactics</Button>}
            <div className="lessons-total">
              <ProgressBar value={done / path.lessons.length} label="Lessons done" />
              <span className="muted">{done} of {path.lessons.length} done</span>
            </div>
          </div>
          {parts.map((part) => {
            const mine = path.lessons.filter((l) => l.part === part)
            return (
              <section key={part} className="lessons-part">
                <h2>{part}</h2>
                <ol className="lessons-path">
                  {mine.map((l) => <Stop key={l.id} lesson={l} next={l.id === path.next} number={path.lessons.indexOf(l) + 1} />)}
                </ol>
              </section>
            )
          })}
        </>
      )}
    </Page>
  )
}

function Stop({ lesson, next, number }: { lesson: LessonCard; next: boolean; number: number }) {
  const { finished, step, best } = lesson.progress
  const state = finished ? 'done' : next ? 'next' : ''
  return (
    <li className={`lessons-stop ${state} ${step > 0 ? 'begun' : ''}`}>
      <span className="lessons-node" aria-hidden>{finished ? <Icon name="check" size={16} /> : number}</span>
      <Link to={`/learn/basics/${lesson.id}`}>
        <strong>{lesson.title}</strong>
        <span className="muted lessons-long">{lesson.why}</span>
        {/* On a phone a finished lesson is only its name and how it went. */}
        {!finished && <span className="muted lessons-short">{firstSentence(lesson.why)}</span>}
        <small>
          {lesson.minutes} min
          {step > 0 && ` · step ${step + 1} of ${lesson.steps}`}
          {step === 0 && finished && best !== null && ` · ${best} of ${lesson.steps} at the first try`}
        </small>
      </Link>
    </li>
  )
}
