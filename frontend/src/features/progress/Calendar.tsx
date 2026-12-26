import { useState, type KeyboardEvent } from 'react'
import type { Progress } from '../home/api'
import { dayNumber, formatDay, formatMinutes } from '../home/days'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

/** How dark a day is: against what the student set out to do in one, so a full day looks full. */
function shade(minutes: number, goal: number): number {
  if (minutes === 0) return 0
  const share = minutes / goal
  return share < 0.5 ? 1 : share < 1 ? 2 : share < 1.5 ? 3 : 4
}

/** The last 12 weeks, a column each, Monday at the top. */
export function Calendar({ days, goal }: { days: Progress['calendar']; goal: number }) {
  const [chosen, setChosen] = useState<number | null>(null)
  const weeks = Math.ceil(days.length / 7)
  const day = days[chosen ?? days.length - 1]
  const said = `${chosen === null ? 'Today' : formatDay(day.day)}: ${
    day.count ? `${day.count} ${day.count === 1 ? 'thing' : 'things'} done, about ${formatMinutes(day.minutes)}` : chosen === null ? 'nothing yet' : 'a day off'}`

  const onKey = (e: KeyboardEvent) => {
    const from = chosen ?? days.length - 1
    const to = { ArrowLeft: from - 7, ArrowRight: from + 7, ArrowUp: from - 1, ArrowDown: from + 1, Home: 0, End: days.length - 1 }[e.key]
    if (to === undefined) return
    e.preventDefault()
    setChosen(Math.max(0, Math.min(days.length - 1, to)))
  }

  return (
    <div className="progress-calendar">
      <div
        className="progress-weeks" tabIndex={0} role="group" onKeyDown={onKey} onBlur={() => setChosen(null)} onPointerLeave={() => setChosen(null)}
        aria-label="Activity over the last 12 weeks. Use the arrow keys to read each day."
        style={{ gridTemplateColumns: `34px repeat(${weeks}, minmax(0, 1fr))` }}
      >
        {DAYS.map((name, i) => <span key={name} className="progress-day-name" style={{ gridArea: `${i + 2} / 1` }}>{i % 2 ? '' : name}</span>)}
        {Array.from({ length: weeks }, (_, w) => {
          // Named where a month starts, and at the very beginning if there's room before the next one.
          const monday = dayNumber(days[w * 7].day)
          const month = formatDay(monday, { month: 'short' })
          const starts = w === 0 ? formatDay(monday + 14, { month: 'short' }) === month : formatDay(monday - 7, { month: 'short' }) !== month
          return starts && <span key={w} className="progress-month" style={{ gridArea: `1 / ${w + 2}` }}>{month}</span>
        })}
        {days.map((d, i) => (
          <i
            key={d.day} className={`progress-cell shade-${shade(d.minutes, goal)} ${i === chosen ? 'chosen' : ''} ${i === days.length - 1 ? 'today' : ''}`}
            style={{ gridArea: `${(i % 7) + 2} / ${Math.floor(i / 7) + 2}` }}
            onPointerEnter={() => setChosen(i)} onPointerDown={() => setChosen(i)}
          />
        ))}
      </div>
      <div className="progress-calendar-foot">
        <p aria-live="polite">{said}</p>
        <span className="progress-shades" aria-hidden>
          Less {[0, 1, 2, 3, 4].map((n) => <i key={n} className={`progress-cell shade-${n}`} />)} More
        </span>
      </div>
    </div>
  )
}
