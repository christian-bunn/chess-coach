import { useEffect, useState } from 'react'
import { Link } from '../../router'
import { Card, Icon, Section } from '../../ui'
import { tactics, type Overview, type ThemeRecord } from '../tactics/api'

/** Fewer puzzles than this and a theme's rating is still a guess. */
const ENOUGH = 5
const MOST = 4

/** Which kinds of tactic the student finds easiest and hardest, from their own puzzle results. Nothing at all until
 * a few themes have enough puzzles behind them to say. */
export function Themes() {
  const [found, setFound] = useState<Overview | null>(null)
  useEffect(() => {
    tactics.overview().then(setFound, () => {}) // the rest of the page does without it
  }, [])
  if (!found) return null
  const known = found.groups.flatMap((g) => g.themes).filter((t) => t.done >= ENOUGH && t.rating !== null)
  // A theme can sit in more than one group.
  const themes = [...new Map(known.map((t) => [t.tag, t])).values()].sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0))
  if (themes.length < 4) return null
  const half = Math.min(MOST, Math.floor(themes.length / 2))
  return (
    <Section title="Tactics by theme" aside={<Link to="/tactics" className="progress-more">All themes <Icon name="right" size="1em" /></Link>}>
      <Card className="progress-themes">
        <List title="Strongest" themes={themes.slice(0, half)} />
        <List title="Worth practising" themes={themes.slice(-half).reverse()} />
      </Card>
    </Section>
  )
}

function List({ title, themes }: { title: string; themes: ThemeRecord[] }) {
  return (
    <div>
      <h3>{title}</h3>
      <ol>
        {themes.map((t) => (
          <li key={t.tag}>
            <Link to={`/tactics/theme/${t.tag}?count=10`}>{t.name}</Link>
            <span className="muted">
              {Math.round(t.rating ?? 0)}{t.success !== null && ` · ${Math.round(t.success * 100)}% of ${t.done}`}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}
