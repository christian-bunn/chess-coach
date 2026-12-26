import { useEffect, useRef, useState, type PointerEvent } from 'react'

const HEIGHT = 128
const EDGE = { top: 14, right: 12, bottom: 12, left: 44 }
/** The least the chart covers from top to bottom, so ten points don't look like a cliff. */
const SPAN = 120

/** The rating after each of the last rated puzzles, as a line. Point at it to read one. With `span` and `label` it
 * draws anything else that goes up and down. */
export function RatingPath({ history, span = SPAN, label = 'Your rating over the last rated puzzles' }: {
  history: { at: string; rating: number }[]
  span?: number
  label?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [chosen, setChosen] = useState<number | null>(null)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const ratings = history.map((h) => h.rating)
  const low = Math.min(...ratings), high = Math.max(...ratings)
  const room = Math.max(0, span - (high - low)) / 2
  const [bottom, top] = [low - room, high + room]
  const x = (i: number) => EDGE.left + (i / Math.max(1, ratings.length - 1)) * (width - EDGE.left - EDGE.right)
  const y = (rating: number) => EDGE.top + ((top - rating) / (top - bottom)) * (HEIGHT - EDGE.top - EDGE.bottom)
  const path = ratings.map((r, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(r).toFixed(1)}`).join('')
  const last = ratings.length - 1
  const lines = [...new Set([low, high])]
  const pick = (e: PointerEvent) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    setChosen(Math.max(0, Math.min(last, Math.round(((px - EDGE.left) / (width - EDGE.left - EDGE.right)) * last))))
  }
  return (
    <div
      className="tactics-path" ref={box} style={{ height: HEIGHT }} role="img" onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setChosen(null)}
      aria-label={`${label}, ${ratings.length} of them: from ${ratings[0]} to ${ratings[last]}, lowest ${low}, highest ${high}.`}
    >
      {width > 0 && (
        <svg width={width} height={HEIGHT} aria-hidden>
          {lines.map((r) => (
            <g key={r}>
              <line x1={EDGE.left} x2={width - EDGE.right} y1={y(r)} y2={y(r)} className="grid" />
              <text x={EDGE.left - 8} y={y(r)} dy="0.35em" textAnchor="end">{r}</text>
            </g>
          ))}
          <path d={path} className="line" />
          {chosen !== null && <line x1={x(chosen)} x2={x(chosen)} y1={EDGE.top} y2={HEIGHT - EDGE.bottom} className="cross" />}
          <circle cx={x(chosen ?? last)} cy={y(ratings[chosen ?? last])} r={4.5} className="dot" />
        </svg>
      )}
      {chosen !== null && (
        <span className="tactics-tip" style={{ left: Math.max(54, Math.min(width - 54, x(chosen))), top: y(ratings[chosen]) }}>
          <strong>{ratings[chosen]}</strong> {new Date(history[chosen].at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
        </span>
      )}
    </div>
  )
}
