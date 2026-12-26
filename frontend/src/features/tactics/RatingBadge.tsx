export interface OwnRating {
  rating: number
  /** False while it still moves in big steps. */
  settled: boolean
}

/** The student's tactics rating, and what the last answer did to it. */
export function RatingBadge({ rating, settled, change }: OwnRating & { change: number | null }) {
  return (
    <div className="tactics-rating">
      <span className="muted">Your tactics rating</span>
      <strong>{rating}</strong>
      {change !== null && (
        // The key starts the little movement again for every new change.
        <em key={`${rating}${change}`} className={change > 0 ? 'up' : change < 0 ? 'down' : ''} aria-live="polite">
          {change > 0 ? `+${change}` : change < 0 ? `−${-change}` : 'no change'}
        </em>
      )}
      {!settled && <span className="muted tactics-settling">still finding your level</span>}
    </div>
  )
}
