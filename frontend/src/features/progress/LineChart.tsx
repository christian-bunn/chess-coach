import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Point } from '../home/api'
import { dayNumber, formatDay } from '../home/days'

const TALL = 210
/** On a phone, where the charts are one under another. */
const SHORT = 156
const phone = window.matchMedia('(max-width: 760px)')
const EDGE = { top: 12, right: 14, bottom: 28, left: 44 }
/** With this many points or fewer, each gets a dot: it's worth seeing that there are only a few. */
const FEW = 14

interface Plotted {
  day: number
  /** In days, with several points on one day spread across it. */
  at: number
  value: number
}

function plot(points: Point[]): Plotted[] {
  const onDay = new Map<string, number>()
  points.forEach((p) => onDay.set(p.day, (onDay.get(p.day) ?? 0) + 1))
  const seen = new Map<string, number>()
  return points.map((p) => {
    const nth = (seen.get(p.day) ?? 0) + 1
    seen.set(p.day, nth)
    const day = dayNumber(p.day)
    return { day, at: day + nth / (onDay.get(p.day)! + 1) - 0.5, value: p.value }
  })
}

/** Round numbers for the side of the chart: about four, a round step apart, that take in everything. `span` is the
 * least it shows, so a few points up or down doesn't look like a cliff. */
function ticksFor(values: number[], span: number, limits: [number, number]): number[] {
  let low = Math.min(...values)
  let high = Math.max(...values)
  if (high - low < span) {
    const middle = (low + high) / 2
    low = middle - span / 2
    high = middle + span / 2
    if (high > limits[1]) [low, high] = [limits[1] - span, limits[1]]
    if (low < limits[0]) [low, high] = [limits[0], limits[0] + span]
  }
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => (high - low) / s <= 4.5) ?? 2000
  const ticks = []
  for (let t = Math.floor(low / step) * step; t < high + step; t += step) {
    ticks.push(t)
    if (t >= high) break
  }
  return ticks
}

/** Which days to name along the bottom: evenly spaced, and no more than fit. */
function dayTicks(from: number, to: number, width: number): number[] {
  const most = Math.max(2, Math.floor(width / 92))
  const step = [1, 2, 3, 4, 7, 10, 14, 21, 28, 42, 56, 91, 182, 364].find((s) => (to - from) / s <= most) ?? 728
  const ticks = []
  for (let day = to; day >= from; day -= step) ticks.unshift(day)
  return ticks
}

/** One measure over time, as a line. `main` is the line; `each`, if given, are single results behind it, as dots, with
 * `main` their running average. Point at it, touch it, or use the arrow keys to read any point. */
export function LineChart({ name, main, each, unit = '', from, to, span, limits = [0, 4000], mainName, eachName, oneName }: {
  name: string
  main: Point[]
  each?: Point[]
  unit?: string
  /** The first and last days to show (see dayNumber). */
  from: number
  to: number
  span: number
  limits?: [number, number]
  mainName?: string
  eachName?: string
  /** One of `each`, where a single one is read out. */
  oneName?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [chosen, setChosen] = useState<number | null>(null)
  const describe = useId()
  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  // Other points: what was chosen isn't there any more.
  useEffect(() => setChosen(null), [main, from])

  // Measured again whenever the width changes, which is when this could.
  const height = phone.matches ? SHORT : TALL
  const line = plot(main)
  const dots = each ? plot(each) : []
  const ticks = ticksFor([...line, ...dots].map((p) => p.value), span, limits)
  const [bottom, top] = [ticks[0], ticks[ticks.length - 1]]
  // A little air at each end, so the first and last dots aren't on the edge.
  const air = Math.max(0.5, (to - from) * 0.015)
  const x = (at: number) => EDGE.left + ((at - from + air) / (to - from + 2 * air)) * (width - EDGE.left - EDGE.right)
  const y = (value: number) => EDGE.top + ((top - value) / (top - bottom)) * (height - EDGE.top - EDGE.bottom)
  const path = line.map((p, i) => `${i ? 'L' : 'M'}${x(p.at).toFixed(1)} ${y(p.value).toFixed(1)}`).join('')
  const few = line.length <= FEW
  const last = line[line.length - 1]
  const at = chosen === null ? null : line[chosen]
  const format = (value: number) => `${Math.round(value * 10) / 10}${unit}`
  const readout = at && `${formatDay(at.day)}: ${dots.length ? `${format(dots[chosen!].value)}, average ${format(at.value)}` : format(at.value)}`

  // Half as wide as the note gets, so it stays inside the card.
  const edge = dots.length ? 104 : 60

  const nearest = (e: PointerEvent) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    let best = 0
    line.forEach((p, i) => {
      if (Math.abs(x(p.at) - px) < Math.abs(x(line[best].at) - px)) best = i
    })
    setChosen(best)
  }
  const onKey = (e: KeyboardEvent) => {
    const from = chosen ?? line.length
    const to = { ArrowLeft: from - 1, ArrowRight: from + 1, Home: 0, End: line.length - 1 }[e.key]
    if (e.key === 'Escape') setChosen(null)
    if (to === undefined) return
    e.preventDefault()
    setChosen(Math.max(0, Math.min(line.length - 1, to)))
  }

  return (
    <div className="progress-chart" ref={box}>
      <div
        className="progress-plot" style={{ height }} tabIndex={0} role="group" aria-describedby={describe}
        aria-label={`${name}, a line chart with ${line.length} ${line.length === 1 ? 'point' : 'points'}. Use the arrow keys to read them.`}
        onPointerMove={nearest} onPointerDown={nearest} onKeyDown={onKey} onBlur={() => setChosen(null)}
        onPointerLeave={(e) => e.pointerType === 'mouse' && setChosen(null)}
      >
        {width > 0 && (
          <svg width={width} height={height} aria-hidden>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={EDGE.left} x2={width - EDGE.right} y1={y(t)} y2={y(t)} className="progress-grid" />
                <text x={EDGE.left - 8} y={y(t)} dy="0.35em" textAnchor="end">{t}{unit}</text>
              </g>
            ))}
            {dayTicks(from, to, width - EDGE.left - EDGE.right).map((day) => (
              <text key={day} x={x(day)} y={height - 8} textAnchor={x(day) > width - 34 ? 'end' : 'middle'}>
                {formatDay(day, to - from > 300 ? { month: 'short', year: '2-digit' } : { day: 'numeric', month: 'short' })}
              </text>
            ))}
            {dots.map((p, i) => <circle key={i} cx={x(p.at)} cy={y(p.value)} r={3.5} className="progress-each" />)}
            {line.length > 1 && !dots.length && (
              <path d={`${path}L${x(last.at).toFixed(1)} ${y(bottom)}L${x(line[0].at).toFixed(1)} ${y(bottom)}Z`} className="progress-wash" />
            )}
            {line.length > 1 && <path d={path} className="progress-line" />}
            {at && <line x1={x(at.at)} x2={x(at.at)} y1={EDGE.top} y2={height - EDGE.bottom} className="progress-cross" />}
            {line.map((p, i) => ((few && !dots.length) || p === last || i === chosen) && (
              <circle key={i} cx={x(p.at)} cy={y(p.value)} r={i === chosen ? 6 : 4.5} className="progress-dot" />
            ))}
          </svg>
        )}
        {at && (
          <div
            className={`progress-tip ${y(at.value) < 84 ? 'below' : ''}`}
            style={{ left: Math.max(edge, Math.min(width - edge, x(at.at))), top: y(at.value) }}
          >
            {dots.length > 0 && <span><strong>{format(dots[chosen!].value)}</strong> {oneName}</span>}
            <span><strong>{format(at.value)}</strong> {mainName}</span>
            <span className="progress-tip-day">{formatDay(at.day)}</span>
          </div>
        )}
      </div>
      {dots.length > 0 && (
        <p className="progress-legend">
          <span><i className="dot" /> {eachName}</span>
          <span><i className="line" /> {mainName}</span>
        </p>
      )}
      <p id={describe} className="progress-hidden" aria-live="polite">{readout}</p>
      <details className="progress-table">
        <summary>Show as a table</summary>
        <div>
          <table>
            <thead><tr><th>Day</th>{dots.length > 0 && <th>{eachName}</th>}<th>{mainName ?? name}</th></tr></thead>
            <tbody>
              {line.map((p, i) => (
                <tr key={i}>
                  <td>{formatDay(p.day, { day: 'numeric', month: 'short', year: 'numeric' })}</td>
                  {dots.length > 0 && <td>{format(dots[i].value)}</td>}
                  <td>{format(p.value)}</td>
                </tr>
              )).reverse()}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
}
