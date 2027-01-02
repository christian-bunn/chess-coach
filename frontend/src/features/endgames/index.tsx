import { Link, useRoute } from '../../router'
import { Button, Chip, Failed, Icon, Loading, Page, ProgressBar } from '../../ui'
import { endgames, type DrillCard } from './api'
import { DrillPage } from './Drill'
import './endgames.css'
import { SmallBoard, Standing, countMoves, useFetched } from './parts'

/** /learn/endgames: every drill, from the easiest up. /learn/endgames/<drill>: one of them. */
export default function EndgamesPage() {
  const { parts } = useRoute()
  return parts[2] ? <DrillPage key={parts[2]} id={parts[2]} /> : <Path />
}

function Path() {
  const { value: path, error, again } = useFetched(endgames.path)
  const next = path?.next ?? null
  return (
    <Page
      title="Endgames"
      back={{ to: '/learn', label: 'Learn' }}
      intro="Play each one out against the engine. Work down the list: the first ones make the later ones easier."
    >
      {error && <Failed error={error} onRetry={again} />}
      {!path && !error && <Loading />}
      {path && (
        <>
          <div className="card endgames-next">
            <div>
              {next ? (
                <>
                  <p className="muted">{next.due ? 'Due for review' : path.summary.tried ? 'Next up' : 'Start here'}</p>
                  <h2>{next.title}</h2>
                  <p className="muted">{next.why}</p>
                </>
              ) : (
                <>
                  <h2>Nothing due right now</h2>
                  <p className="muted">You've been through the whole path. Each drill comes back when it's time to check it.</p>
                </>
              )}
            </div>
            {next && (
              <Button variant="primary" size="large" to={`/learn/endgames/${next.id}`}>
                {next.due ? 'Review it' : path.summary.tried ? 'Go on' : 'Start'}
              </Button>
            )}
            <div className="endgames-total">
              <ProgressBar value={path.summary.done / path.summary.total} label="Drills done" />
              <span className="muted">
                {path.summary.done} of {path.summary.total} done
                {path.summary.due > 0 && ` · ${path.summary.due} due`}
                {path.summary.mastered > 0 && ` · ${path.summary.mastered} mastered`}
              </span>
            </div>
          </div>
          {path.groups.map((group) => (
            <section key={group.name} className="endgames-group">
              <h2>
                {group.name}
                <span className="muted">{group.drills.filter((d) => d.progress.wins > 0).length} of {group.drills.length}</span>
              </h2>
              <ol className="endgames-path">
                {group.drills.map((d) => <Step key={d.id} drill={d} next={next?.id === d.id} />)}
              </ol>
            </section>
          ))}
        </>
      )}
    </Page>
  )
}

function Step({ drill, next }: { drill: DrillCard; next: boolean }) {
  const { progress } = drill
  const goal = drill.goal === 'win' ? 'Win it' : 'Hold the draw'
  const state = progress.is_due ? 'due' : progress.wins > 0 ? 'done' : next ? 'next' : ''
  return (
    <li className={`endgames-step ${state}`}>
      <span className="endgames-node" aria-hidden>
        {state === 'done' ? <Icon name="check" size={16} /> : state === 'due' ? <Icon name="refresh" size={15} /> : null}
      </span>
      <Link to={`/learn/endgames/${drill.id}`} className="card pressable endgames-step-card">
        <SmallBoard fen={drill.fen} side={drill.side} />
        <span className="endgames-step-text">
          <strong>{drill.title}</strong>
          <span className="endgames-chips">
            <span className="endgames-kind">
              <Chip tone={drill.goal === 'win' ? 'plain' : 'info'}>{goal}</Chip>
              {drill.stretch && <Chip>A stretch</Chip>}
            </span>
            <Standing progress={progress} />
          </span>
          {/* On a phone, the same in one quiet line. */}
          <span className="endgames-step-note">
            {[goal, drill.stretch && 'a stretch', progress.best_moves !== null && `best: ${countMoves(progress.best_moves)}`].filter(Boolean).join(' · ')}
          </span>
          {progress.best_moves !== null && <span className="endgames-quickest">Quickest win: {countMoves(progress.best_moves)}</span>}
        </span>
        <Icon name="right" className="icon endgames-go" />
      </Link>
    </li>
  )
}
