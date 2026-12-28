import { useMemo, type PointerEvent } from 'react'
import type { ReviewSnapshot } from '../board/game'
import { GRADE_META } from '../board/grades'
import { keyMoments, winningChances } from './review'

const WIDTH = 600
const HEIGHT = 120

/** The student's winning chances over the game. Tapping or sliding along it shows that move on the board. */
export function ChanceGraph({ review, selected, onSelect, compact = false }: {
  review: ReviewSnapshot
  selected: number
  onSelect: (ply: number) => void
  /** A short one with no caption, for under the list of moves. */
  compact?: boolean
}) {
  const chances = useMemo(() => winningChances(review), [review])
  const marks = useMemo(() => keyMoments(review), [review])
  const plies = review.plies.length
  if (plies === 0) return null
  const x = (i: number) => (i / plies) * WIDTH
  const y = (chance: number) => (1 - chance / 100) * HEIGHT
  const line = chances.map((c, i) => `${x(i).toFixed(1)},${y(c).toFixed(1)}`).join(' ')

  const pick = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const ply = Math.round(((e.clientX - box.left) / box.width) * plies)
    onSelect(Math.min(plies, Math.max(0, ply)))
  }
  return (
    <figure className={compact ? 'rev-graph compact' : 'rev-graph'} title={compact ? 'Your winning chances. Tap anywhere on it to see that move.' : undefined}>
      <div
        className="rev-graph-plot"
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId)
          pick(e)
        }}
        onPointerMove={(e) => e.buttons > 0 && pick(e)}
      >
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" role="img" aria-label="Your winning chances over the game">
          <polygon points={`0,${HEIGHT} ${line} ${WIDTH},${HEIGHT}`} className="rev-graph-area" />
          <line x1={0} x2={WIDTH} y1={HEIGHT / 2} y2={HEIGHT / 2} className="rev-graph-even" />
          <line x1={x(selected)} x2={x(selected)} y1={0} y2={HEIGHT} className="rev-graph-at" />
        </svg>
        {/* Dots outside the drawing, which stretches: they'd be ovals in it. */}
        {marks.map((g) => (
          <i
            key={g.ply}
            style={{ left: `${(x(g.ply) / WIDTH) * 100}%`, top: `${(y(chances[g.ply]) / HEIGHT) * 100}%`, background: GRADE_META[g.classification].color }}
          />
        ))}
      </div>
      {!compact && <figcaption className="muted">Your winning chances. Tap anywhere on it to see that move.</figcaption>}
    </figure>
  )
}
