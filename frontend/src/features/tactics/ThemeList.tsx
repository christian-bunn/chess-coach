import { useState } from 'react'
import { Link } from '../../router'
import { Button, Section } from '../../ui'
import type { Overview } from './api'

/** How many are listed before "Show all". */
const SHORT = 8

/** Every theme with enough puzzles behind it to say, the weakest first: how often it's solved at the first try, and how
 * its rating compares with the student's own. Each goes to ten puzzles of it. */
export function ThemeList({ found }: { found: Overview }) {
  const [all, setAll] = useState(false)
  const known = found.groups.flatMap((g) => g.themes)
    .flatMap(({ tag, name, success, rating }) => (success === null || rating === null ? [] : [{ tag, name, success, gap: rating - found.rating }]))
    .sort((a, b) => a.gap - b.gap)
  if (!known.length) return null
  return (
    <Section title="How you do by theme">
      <p className="muted">The weakest first, beside your tactics rating. Choose one for 10 puzzles.</p>
      <ul className="tactics-table">
        {known.slice(0, all ? undefined : SHORT).map(({ tag, name, success, gap }) => (
          <li key={tag}>
            <Link to={`/tactics/theme/${tag}?count=10`}>
              <strong>{name}</strong>
              <span className="muted">{Math.round(success * 100)}% at the first try</span>
              <span className={`gap ${gap >= 25 ? 'up' : gap <= -25 ? 'down' : ''}`}>
                {gap > 0 ? `${gap} above` : gap < 0 ? `${-gap} below` : 'the same'}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {known.length > SHORT && (
        <div><Button size="small" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${known.length}`}</Button></div>
      )}
    </Section>
  )
}
