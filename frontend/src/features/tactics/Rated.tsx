import { useEffect, useMemo, useState } from 'react'
import { Empty, Failed, Loading, Page, Tabs } from '../../ui'
import { tactics, type Level } from './api'
import type { OwnRating } from './RatingBadge'
import { Trainer, type Source } from './Trainer'

const LEVELS: { id: Level; label: string }[] = [
  { id: 'easier', label: 'Easier' },
  { id: 'normal', label: 'Normal' },
  { id: 'harder', label: 'Harder' },
]
const KEY = 'chess-coach.tactics.level'

function savedLevel(): Level {
  try {
    const saved = localStorage.getItem(KEY)
    return LEVELS.find((l) => l.id === saved)?.id ?? 'normal'
  } catch {
    return 'normal'
  }
}

/** Rated puzzles, one after another, about as hard as the student likes them. */
export function Rated() {
  const [own, setOwn] = useState<OwnRating | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [level, setLevel] = useState(savedLevel)
  const source = useMemo<Source>(() => ({
    first: () => tactics.next([], level),
    answer: (puzzle, answer) => tactics.result(puzzle.id, 'rated', answer, { level, more: true }),
  }), [level])
  const load = () => {
    setError(null)
    tactics.overview().then(setOwn, (e: Error) => setError(e.message))
  }
  useEffect(load, [])
  const choose = (next: Level) => {
    setLevel(next)
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // It holds until the page is left.
    }
  }
  if (!own) {
    return (
      <Page title="Rated puzzles" back={{ to: '/tactics', label: 'Tactics' }}>
        {error ? <Failed error={error} onRetry={load} /> : <Loading what="Finding a puzzle…" />}
      </Page>
    )
  }
  return (
    <Trainer
      title="Rated puzzles" source={source} rated={own} keep={`rated-${new Date().toDateString()}`}
      extra={<div className="tactics-level"><Tabs label="How hard the puzzles are" options={LEVELS} value={level} onChange={choose} /></div>}
      empty={<Empty icon="target" title="No puzzles">The puzzle file seems to be missing.</Empty>}
    />
  )
}
