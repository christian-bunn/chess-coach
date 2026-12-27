import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Link } from '../../router'
import { useApp } from '../../state'
import { Card, Failed, Icon, Loading, Page, Section, Stat, Tabs } from '../../ui'
import { homeApi, type Point, type Progress, type Series } from '../home/api'
import { dayNumber, formatMinutes } from '../home/days'
import { Calendar } from './Calendar'
import { Games } from './Games'
import { LineChart } from './LineChart'
import { Milestones } from './Milestones'
import { Practice } from './Practice'
import { Themes } from './Themes'
import './progress.css'

type Range = '30' | '90' | 'all'
const RANGES: { id: Range; label: string }[] = [{ id: '30', label: '30 days' }, { id: '90', label: '3 months' }, { id: 'all', label: 'All time' }]

/** Whether things are getting better, and where the time went. */
export default function ProgressPage() {
  const { offline } = useApp()
  const [progress, setProgress] = useState<Progress | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [range, setRange] = useState<Range>('90')
  const load = useCallback(() => {
    homeApi.progress().then(
      (found) => {
        setProgress(found)
        setError(null)
      },
      (e: Error) => setError(e.message),
    )
  }, [])
  useEffect(load, [load, offline])

  if (!progress) {
    return (
      <Page title="Progress">
        {offline ? <p className="muted">Your charts and milestones will be here as soon as it's back.</p>
          : error ? <Failed error={error} onRetry={load} /> : <Loading what="Adding it all up…" />}
      </Page>
    )
  }

  const { charts, streak, week, today } = progress
  const minutes = progress.calendar.slice(-30).reduce((n, d) => n + d.minutes, 0)
  const started = progress.totals.all.length > 0
  const shared = { range, today: dayNumber(today) }
  return (
    <Page title="Progress" intro={started ? undefined : 'Everything you do here adds to this page. It fills in as you go.'}>
      <Section title="Getting stronger" aside={<Tabs label="How far back" options={RANGES} value={range} onChange={setRange} />}>
        <div className="progress-charts">
          <Chart
            {...shared} name="Tactics rating" series={charts.tactics} span={100} carry
            none={<>Solve a <Link to="/tactics/rated">rated puzzle</Link> and your rating starts here.</>}
          />
          <Chart
            {...shared} name="Playing rating" series={charts.playing} span={100} carry
            none={<>Finish a <Link to="/play/new">game</Link> without the coach's help and your rating starts here.</>}
          />
          <Chart
            {...shared} name="Game accuracy" series={charts.accuracy} average={charts.accuracy_average} unit="%" span={30} limits={[0, 100]}
            none={<>Finish a <Link to="/play/new">game</Link> to see how close your moves were to the engine's.</>}
          />
          {charts.threats && charts.threats.points.length > 0 && (
            <Chart
              {...shared} name="Threats spotted" series={charts.threats} average={charts.threats_average} unit="%" span={30}
              limits={[0, 100]} none={null}
            />
          )}
          {charts.survival.points.length > 1 && (
            <Chart {...shared} name="Survival, best run of the day" series={charts.survival} span={10} none={null} />
          )}
          {charts.sprint.points.length > 1 && (
            <Chart {...shared} name="Sprint, best run of the day" series={charts.sprint} span={10} none={null} />
          )}
          <Card className="progress-bests">
            <h3>Personal bests</h3>
            <div>
              <Stat label="Survival" value={charts.survival.best ?? '–'} note={charts.survival.best === null ? <Link to="/tactics/survival">Try a run</Link> : 'puzzles in a run'} />
              <Stat label="Sprint" value={charts.sprint.best ?? '–'} note={charts.sprint.best === null ? <Link to="/tactics/sprint">Try a run</Link> : 'puzzles in 3 minutes'} />
              <Stat label="Longest streak" value={streak.longest} note={streak.longest === 1 ? 'day in a row' : 'days in a row'} />
              <Stat label="Best game" value={charts.accuracy.best === null ? '–' : `${Math.round(charts.accuracy.best)}%`} note="accuracy" />
            </div>
          </Card>
        </div>
      </Section>
      <Section title="Showing up">
        <Card className="progress-activity">
          <Calendar days={progress.calendar} goal={progress.minutes_a_day} />
          <div className="progress-activity-stats">
            <Stat label="Now" value={<><Icon name="flame" size="0.9em" /> {streak.current}</>} note={streak.current === 1 ? 'day in a row' : 'days in a row'} />
            <Stat label="This week" value={`${week.days} of ${week.days_goal}`} note={week.met ? 'days, goal reached' : 'days'} />
            <Stat label="Last 30 days" value={formatMinutes(minutes)} note="of practice, about" />
          </div>
        </Card>
      </Section>
      <Themes />
      <Games />
      {started && <Section title="Where the time went"><Practice totals={progress.totals} /></Section>}
      <Milestones milestones={progress.milestones} />
    </Page>
  )
}

/** One measure: where it is now, how far it has come in the period, and the line. */
function Chart({ name, series, average, range, today, unit = '', span, limits, carry = false, none }: {
  name: string
  series: Series
  average?: Series
  range: Range
  today: number
  unit?: string
  span: number
  limits?: [number, number]
  /** A rating holds until it changes, so the line starts from where it stood when the period began. */
  carry?: boolean
  none: ReactNode
}) {
  const points = series.points
  if (points.length === 0) {
    return (
      <Card className="progress-chart-card empty-chart">
        <h3>{name}</h3>
        <p className="muted">{none}</p>
      </Card>
    )
  }
  const start = range === 'all' ? -Infinity : today - Number(range) + 1
  const since = <T extends Point>(all: T[]) => all.filter((p) => dayNumber(p.day) >= start)
  const recent = since(points)
  const earlier = points.length - recent.length
  const before = points[earlier - 1]
  const line = carry && before && recent.length
    ? [{ day: new Date(start * 86_400_000).toISOString().slice(0, 10), value: before.value }, ...recent.filter((p) => dayNumber(p.day) > start)]
    : recent
  const main = average ? since(average.points) : line
  const latest = average ? average.latest : series.latest
  // From the first point shown, so it's the change the line shows. An average of a few games says nothing yet.
  const change = main.length > (average ? 4 : 1) ? Math.round(main[main.length - 1].value - main[0].value) : null
  const measured = unit === '%' && change ? (Math.abs(change) === 1 ? ' point' : ' points') : ''
  const from = line.length ? Math.min(dayNumber(line[0].day), today - 6) : today
  return (
    <Card className="progress-chart-card">
      <header>
        <h3>{name}</h3>
        <p>
          <strong>{Math.round(latest ?? 0)}{unit}</strong>
          {change !== null && (
            <span className={change > 0 ? 'up' : 'muted'}>{change > 0 ? `up ${change}${measured}` : change < 0 ? `down ${-change}${measured}` : 'steady'}{range === 'all' ? ' since you began' : ` in ${range === '30' ? '30 days' : '3 months'}`}</span>
          )}
        </p>
      </header>
      {recent.length === 0 ? (
        <p className="muted progress-quiet">Nothing new in this period. Choose a longer one to see the line.</p>
      ) : (
        <>
          <LineChart
            name={name} main={main} each={average && recent} unit={unit} from={from} to={today} span={span} limits={limits}
            mainName={average && 'average of the last 10'} eachName={average && 'each game'} oneName={average && 'this game'}
          />
          {points.length < 5 && (
            <p className="muted progress-note">
              {average
                ? `From ${points.length} ${points.length === 1 ? 'game' : 'games'} so far, so it will jump around at first.`
                : points.length === 1 ? 'One day so far. The line starts with the next.' : `Only ${points.length} days so far, so it will jump around at first.`}
            </p>
          )}
        </>
      )}
    </Card>
  )
}
