import { Link, navigate, useRoute } from '../../router'
import { fromNow } from '../../time'
import { Button, Chip, Empty, Failed, Icon, Loading, Page, Section } from '../../ui'
import '../endgames/endgames.css'
import { SmallBoard, useFetched } from '../endgames/parts'
import { useKeys } from '../tactics/useKeys'
import { finish, type Drill, type DrillList } from './api'
import { DrillPage } from './Drill'
import './finish.css'
import { addressOf, against } from './words'

/** /tactics/finish: every won position that got away. /tactics/finish/<id>: one of them, to play out. */
export default function FinishPage() {
  const { parts } = useRoute()
  return parts[2] ? <DrillPage key={parts[2]} id={parts[2]} /> : <List />
}

function List() {
  const { value: found, error, again } = useFetched(finish.list)
  const next = found?.drills.find((d) => d.is_due) ?? null
  useKeys(next !== null, () => next && navigate(addressOf(next.id)), { scrolls: true })
  return (
    <Page
      title="Finish it off"
      back={{ to: '/tactics', label: 'Tactics' }}
      intro="Positions from your own games where you were winning and didn't win. Play them out against a bot until you do."
    >
      {error && <Failed error={error} onRetry={again} />}
      {!found && !error && <Loading />}
      {found && (found.drills.length === 0 ? (
        <Empty icon="flag" title="No wins have got away yet" action={<Button icon="search" to="/analyse/games">Your games</Button>}>
          When you've been clearly winning a game and it ends in a draw or a loss, the last position you were still
          winning will show up here by itself. The game has to be analysed first, which happens in the background for the
          games you play here and the ones you import. Coached games count too.
        </Empty>
      ) : (
        <Drills found={found} next={next} />
      ))}
    </Page>
  )
}

function Drills({ found: { drills, summary }, next }: { found: DrillList; next: Drill | null }) {
  const due = drills.filter((d) => d.is_due)
  const mastered = drills.filter((d) => !d.is_due && d.mastered)
  const coming = drills.filter((d) => !d.is_due && !d.mastered)
  return (
    <>
      <div className="card endgames-next finish-due">
        <div>
          <h2>{next ? `${summary.due} due now` : 'Nothing due right now'}</h2>
          <p className="muted">
            {next
              ? 'Win one without help and it comes back later each time. If it gets away again, it comes back tomorrow.'
              : summary.next_due && `The next one comes back ${fromNow(summary.next_due)}. You can play any of them before that, for practice.`}
          </p>
        </div>
        {next && <Button variant="primary" size="large" icon="start" to={addressOf(next.id)}>Start</Button>}
      </div>
      <Group title="Due now" drills={due} />
      <Group title="Coming up" drills={coming} />
      <Group title="Mastered" drills={mastered} />
    </>
  )
}

function Group({ title, drills }: { title: string; drills: Drill[] }) {
  if (drills.length === 0) return null
  return (
    <Section title={title}>
      <ul className="finish-list">
        {drills.map((d) => (
          <li key={d.id}>
            <Link to={addressOf(d.id)} className="card pressable endgames-step-card">
              <SmallBoard fen={d.fen} side={d.color} />
              <span className="endgames-step-text">
                <strong>{against(d)}, move {d.move}</strong>
                <span className="endgames-chips">
                  <Chip>{d.outcome === 'draw' ? 'Ended in a draw' : 'Ended in a loss'}</Chip>
                  {d.mastered && <Chip tone="good"><Icon name="star" size="1em" /> Mastered</Chip>}
                </span>
                <span className="endgames-quickest">
                  {d.reviews === 0 ? 'Not tried yet' : `Won ${d.wins} of ${d.reviews} ${d.reviews === 1 ? 'try' : 'tries'}`}
                  {!d.is_due && ` · ${d.reviews === 0 ? 'ready' : 'back'} ${fromNow(d.due)}`}
                </span>
              </span>
              <Icon name="right" className="icon endgames-go" />
            </Link>
          </li>
        ))}
      </ul>
    </Section>
  )
}
