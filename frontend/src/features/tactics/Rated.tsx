import { useEffect, useState } from 'react'
import { Empty, Failed, Loading, Page } from '../../ui'
import { tactics } from './api'
import type { OwnRating } from './RatingBadge'
import { Trainer, type Source } from './Trainer'

const SOURCE: Source = {
  first: () => tactics.next([]),
  answer: (puzzle, answer) => tactics.result(puzzle.id, 'rated', answer, { more: true }),
}

/** Rated puzzles, one after another. */
export function Rated() {
  const [own, setOwn] = useState<OwnRating | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => {
    setError(null)
    tactics.overview().then(setOwn, (e: Error) => setError(e.message))
  }
  useEffect(load, [])
  if (!own) {
    return (
      <Page title="Rated puzzles" back={{ to: '/tactics', label: 'Tactics' }}>
        {error ? <Failed error={error} onRetry={load} /> : <Loading what="Finding a puzzle…" />}
      </Page>
    )
  }
  return (
    <Trainer
      title="Rated puzzles" source={SOURCE} rated={own}
      empty={<Empty icon="target" title="No puzzles">The puzzle file seems to be missing.</Empty>}
    />
  )
}
