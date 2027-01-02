import { useEffect, useState } from 'react'
import { Link, navigate } from '../../router'
import { Button, Icon, ProgressBar, Ring, type IconName } from '../../ui'
import { isTyping } from '../../ui/keys'
import { homeApi, type Plan, type Task, type TaskKind } from './api'

const ICONS: Record<TaskKind, IconName> = {
  mistakes: 'refresh', lines: 'book', openings: 'compass', tactics: 'target', game: 'pawn', 'new-line': 'book',
  lesson: 'bulb', endgame: 'king', mate: 'crown', vision: 'eye', run: 'bolt', finish: 'flag', safe: 'shield', spot: 'question',
}

const howMuch = (task: Task) => (task.amount > 1 ? `${task.done} of ${task.amount} done` : null)

const minutesLeft = (task: Task) => Math.ceil(task.minutes * (1 - task.done / task.amount))

/** Why a task is there, in two parts: the first sentence, and the rest, which a phone leaves out until it's next. */
function Why({ text }: { text: string }) {
  const [, first, rest] = /^(.*?[.!?])(\s+[A-Z0-9].*)$/s.exec(text) ?? [null, text, '']
  return <span>{first}{rest && <span className="home-task-rest">{rest}</span>}</span>
}

/** Today's plan: what's done, the next thing with the one big button, and what comes after. */
export function PlanCard({ plan, playing, onChange }: {
  plan: Plan
  /** There's a game going, so the plan's game is that one. */
  playing: boolean
  onChange: (plan: Plan) => void
}) {
  const next = plan.tasks.find((t) => t.id === plan.next)
  const carryOn = playing && next?.kind === 'game'
  const go = carryOn ? '/play' : next?.page

  // Enter or Space starts the next thing, unless something else has the focus.
  useEffect(() => {
    if (!go) return
    const onKey = (e: KeyboardEvent) => {
      const nothingFocused = !document.activeElement || document.activeElement === document.body
      if ((e.key !== 'Enter' && e.key !== ' ') || e.repeat || isTyping(e) || !nothingFocused) return
      e.preventDefault()
      navigate(go)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go])

  return (
    <section className="card home-plan" aria-label="Today's plan">
      {plan.finished ? <Finished plan={plan} /> : (
        <header className="home-plan-head">
          <div>
            <h2>Today's plan</h2>
            <p className="muted">{plan.text}</p>
          </div>
          {plan.total > 0 && <Ring value={plan.done / plan.total} size={58}>{plan.done}/{plan.total}</Ring>}
        </header>
      )}
      <ol className="home-tasks">
        {plan.tasks.map((task) => (
          <li key={task.id} className={task.complete ? 'done' : task === next ? 'next' : ''}>
            <span className="home-node" role={task.complete ? 'img' : undefined} aria-label={task.complete ? 'Done' : undefined}>
              <Icon name={task.complete ? 'check' : ICONS[task.kind]} size={17} />
            </span>
            {task === next && go ? (
              <div className="home-next">
                <h3>{task.title}</h3>
                <p>{task.why}</p>
                {task.done > 0 && (
                  <div className="home-part">
                    <ProgressBar value={task.done / task.amount} label={task.title} />
                    <span>{howMuch(task)}</span>
                  </div>
                )}
                <div className="home-next-go">
                  <Button variant="primary" size="large" icon="start" to={go}>
                    {carryOn ? 'Carry on with your game' : task.done > 0 ? 'Carry on' : 'Start'}
                  </Button>
                  <span className="muted">about {minutesLeft(task)} min{task.done > 0 && ' to go'}</span>
                </div>
              </div>
            ) : (
              <Link to={task.page} className="home-task">
                <span className="home-task-text">
                  <strong>{task.title}</strong>
                  {!task.complete && <Why text={task.why} />}
                </span>
                <span className="home-task-time">{!task.complete && ((task.done > 0 && howMuch(task)) || `${task.minutes} min`)}</span>
              </Link>
            )}
          </li>
        ))}
      </ol>
      {!plan.finished && plan.total > 0 && <Different onChange={onChange} />}
    </section>
  )
}

function Different({ onChange }: { onChange: (plan: Plan) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  return (
    <footer className="home-plan-foot">
      <Button
        variant="quiet" size="small" icon="refresh" disabled={busy}
        title="Change the tasks that aren't finished yet"
        onClick={() => {
          setBusy(true)
          setError(null)
          homeApi.anotherPlan().then(onChange, (e: Error) => setError(e.message)).finally(() => setBusy(false))
        }}
      >
        Different tasks
      </Button>
      {error && <span className="muted" role="alert">{error}</span>}
    </footer>
  )
}

function Finished({ plan }: { plan: Plan }) {
  const { extra } = plan
  return (
    <header className="home-finished">
      <span className="home-trophy"><Icon name="trophy" size={34} /></span>
      <h2>{plan.text}</h2>
      {extra?.complete ? (
        <p className="muted">And one more on top. Enjoy the rest of your day.</p>
      ) : extra ? (
        <div className="home-extra">
          <span className="home-task-text">
            <strong>If you feel like one more: {extra.title}</strong>
            <span>{extra.why} About {extra.minutes} minutes.</span>
          </span>
          <Button icon={ICONS[extra.kind]} to={extra.page}>Have a go</Button>
        </div>
      ) : (
        <p className="muted">That's everything for today. See you next time.</p>
      )}
    </header>
  )
}
