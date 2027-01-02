import { useCallback, useEffect, useState } from 'react'
import { Link } from '../../router'
import { useApp } from '../../state'
import { Button, Failed, Icon, Loading, Page } from '../../ui'
import type { GameSummary } from '../games/api'
import { homeApi, type Home, type RatingNow, type Streak, type Week } from './api'
import { dayNumber } from './days'
import './home.css'
import { FeedbackLink } from '../feedback/FeedbackLink'
import { HomeScreenTip } from './HomeScreenTip'
import { PlanCard } from './PlanCard'
import { Setup } from './Setup'

// What Home showed last, so coming back to it doesn't start from an empty page.
let last: Home | null = null

const greeting = (hour: number) => (hour < 5 ? 'Hello' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening')

/** The first page of the day: what to do, and one button to start it. */
export default function HomePage() {
  const { offline, coach } = useApp()
  const [home, setHome] = useState(last)
  const [error, setError] = useState<string | null>(null)
  const show = useCallback((found: Home) => {
    last = found
    setHome(found)
    setError(null)
  }, [])
  const load = useCallback(() => {
    homeApi.get().then(show, (e: Error) => setError(e.message))
  }, [show])

  // Again when the engine is back, and when the window is: it may be another day by then.
  useEffect(load, [load, offline])
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [load])

  if (home?.setup) return <Setup options={home.setup} onDone={show} />

  const now = new Date()
  const title = greeting(now.getHours())
  const date = now.toLocaleDateString('en-AU', { weekday: 'long', day: 'numeric', month: 'long' }).replace(',', '')
  if (!home?.plan) {
    return (
      <Page title={title} intro={date}>
        {/* The app says so itself while the engine can't be reached. */}
        {offline ? <p className="muted">Today's plan will be here as soon as it's back.</p>
          : error ? <Failed error={error} onRetry={load} /> : <Loading what="Making today's plan…" />}
      </Page>
    )
  }

  const { plan } = home
  const playing = coach.phase !== 'setup' && coach.phase !== 'over'
  // Then the plan's own button goes back to it.
  const gameIsNext = plan.tasks.find((t) => t.id === plan.next)?.kind === 'game'
  return (
    <Page title={title} intro={date}>
      {error && !offline && <Failed error={error} onRetry={load} />}
      {home.milestones.length > 0 && (
        <Link to="/progress" className="home-milestones">
          <Icon name="star" size={26} />
          <span>
            <strong>{home.milestones.length === 1 ? 'New milestone' : `${home.milestones.length} new milestones`}: {home.milestones.map((m) => m.title).join(', ')}</strong>
            {home.milestones.length === 1 && <span>{home.milestones[0].description}</span>}
          </span>
        </Link>
      )}
      <div className="home-columns">
        <div className="home-main">
          {plan.total > 0 ? (
            <PlanCard plan={plan} playing={playing} onChange={(p) => show({ ...home, plan: p })} />
          ) : (
            <section className="card home-plan home-nothing">
              <h2>Start with a game</h2>
              <p className="muted">{plan.text}</p>
              <Button variant="primary" size="large" icon="pawn" to="/play/new">Play a game</Button>
            </section>
          )}
          <QuickStarts />
          <HomeScreenTip />
          <FeedbackLink />
        </div>
        <aside className="home-side as-rows">
          {playing && !gameIsNext && (
            <div className="card home-game">
              <h3>Your game is waiting</h3>
              <p className="muted">
                Move {Math.floor(coach.plies.length / 2) + 1}{coach.level && ` against ${coach.level.name}`}. You're {coach.userColor}.
              </p>
              <Button to="/play" icon="pawn">Back to the game</Button>
            </div>
          )}
          <StreakCard streak={home.streak} week={home.week} today={dayNumber(plan.day) - dayNumber(home.week.start)} />
          {home.last_game && <LastGame game={home.last_game} />}
          <Link to="/progress" className="card pressable home-ratings">
            <Rating name="Tactics" now={home.ratings.tactics} days={home.ratings.days} none="Starts with your first rated puzzle" />
            <Rating name="Playing" now={home.ratings.playing} days={home.ratings.days} none="Starts with a game without the coach" />
            <span className="home-more">All your progress <Icon name="right" size="1em" /></span>
          </Link>
        </aside>
      </div>
    </Page>
  )
}

/** Straight to the things people open the app for, whatever the plan says. */
function QuickStarts() {
  // Today's puzzle is the same all day; it's ticked once it's been answered.
  const [daily, setDaily] = useState<{ done: boolean } | null>(null)
  useEffect(() => {
    homeApi.dailyPuzzle().then(setDaily, () => {})
  }, [])
  return (
    <nav className="home-quick" aria-label="Or go straight to">
      <span className="muted">Or go straight to</span>
      <div>
        {daily && (
          <Button to="/tactics/daily" icon={daily.done ? 'check' : 'star'}>{daily.done ? 'Today’s puzzle, done' : 'Today’s puzzle'}</Button>
        )}
        <Button to="/tactics/rated" icon="target">Rated puzzles</Button>
        <Button to="/play/new" icon="pawn">A game</Button>
        <Button to="/analyse" icon="search">The analysis board</Button>
      </div>
    </nav>
  )
}

const OUTCOME = { win: 'You won', loss: 'You lost', draw: 'A draw' } as const

function LastGame({ game }: { game: GameSummary }) {
  const how = game.outcome ? OUTCOME[game.outcome] : 'Not finished'
  const accuracy = game.accuracy === null ? null : `${Math.round(game.accuracy)}% accuracy`
  return (
    <div className="card home-last">
      <h3>Your last game</h3>
      <p className="muted">
        {how} against {game.opponent}, as {game.color}{accuracy && `, ${accuracy}`}.
        {game.status !== 'done' && ' It hasn’t been gone over yet.'}
      </p>
      <Button to={`/analyse/games/${game.id}`} icon="search">{game.status === 'done' ? 'Review it' : 'Open it'}</Button>
    </div>
  )
}

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

/** `today` is its place in the week, 0 for Monday. */
function StreakCard({ streak, week, today }: { streak: Streak; week: Week; today: number }) {
  const timed = week.minutes > 0 && week.minutes_goal > 0
  return (
    <div className="card home-streak">
      <div className="home-streak-count">
        <Icon name="flame" size={30} className={`icon ${streak.current > 0 ? 'lit' : ''}`} />
        {streak.current > 0 ? (
          <>
            <strong>{streak.current}</strong>
            <span>{streak.current === 1 ? 'day' : 'days'} in a row</span>
          </>
        ) : (
          <h3>Ready when you are</h3>
        )}
      </div>
      <p className="muted">{streak.today ? week.text : streak.text}</p>
      <ol className="home-week" aria-label="This week">
        {week.done.map((done, i) => (
          <li key={DAYS[i]} className={`${done ? 'done' : ''} ${i === today ? 'today' : ''}`}>
            <span aria-hidden>{DAYS[i][0]}</span>
            <i role="img" aria-label={`${DAYS[i]}: ${done ? 'practised' : i > today ? 'to come' : i === today ? 'not yet' : 'a day off'}`}>
              {done && <Icon name="check" size={13} />}
            </i>
          </li>
        ))}
      </ol>
      {(!streak.today || timed) && (
        <p className="muted home-week-goal">
          {!streak.today && week.text}
          {timed && ` About ${week.minutes} of ${week.minutes_goal} minutes${streak.today ? ' this week' : ''}.`}
        </p>
      )}
    </div>
  )
}

function Rating({ name, now, days, none }: { name: string; now: RatingNow; days: number; none: string }) {
  const change = Math.round(now.change ?? 0)
  return (
    <span className="home-rating">
      <span className="home-rating-name">{name} rating</span>
      {now.rating === null ? (
        <span className="muted">{none}</span>
      ) : (
        <>
          <strong>{now.rating}</strong>
          {now.change !== null && (
            <span className={change > 0 ? 'up' : 'muted'}>
              {change > 0 ? `up ${change}` : change < 0 ? `down ${-change}` : 'steady'} in {days} days
            </span>
          )}
        </>
      )}
    </span>
  )
}
