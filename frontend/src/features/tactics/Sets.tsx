import { useMemo, useState } from 'react'
import { Button, Empty } from '../../ui'
import { tactics, type FullPuzzle } from './api'
import { setOf } from './MissedPuzzles'
import { Trainer, type Source } from './Trainer'

/** A list of puzzles to go through, fetched once. */
function listSource(fetch: () => Promise<FullPuzzle[]>): Source {
  let list: FullPuzzle[] = []
  let at = 0
  return {
    first: async () => {
      list = await fetch()
      at = 0
      return list[0] ?? null
    },
    answer: async (puzzle, answer) => {
      const recorded = await tactics.result(puzzle.id, 'theme', answer)
      at = list.indexOf(puzzle) + 1
      return { ...recorded, next: list[at] ?? null }
    },
  }
}

/** Particular puzzles again: the ones missed in a Survival, a Sprint or a set. */
export function PuzzleSet({ ids }: { ids: string[] }) {
  const key = ids.join(',')
  const [round, setRound] = useState(0)
  const source = useMemo(() => listSource(() => tactics.puzzles(key.split(',').filter(Boolean))), [key, round])
  return (
    <Trainer
      key={`${key}#${round}`} title="Another look" source={source}
      restart={{ to: setOf(ids), go: () => setRound((n) => n + 1) }}
      empty={
        <Empty icon="target" title="Nothing to go over" action={<Button variant="primary" to="/tactics">Back to Tactics</Button>}>
          Those puzzles aren’t in the set any more.
        </Empty>
      }
    />
  )
}

/** The missed puzzles whose day has come. */
export function Missed() {
  const source = useMemo(() => listSource(tactics.missed), [])
  return (
    <Trainer
      title="Puzzles you missed" source={source} more
      empty={
        <Empty icon="check" title="All caught up" action={<Button variant="primary" to="/tactics/rated">Solve new ones</Button>}>
          A puzzle you miss comes back here the next day, then again later on, until it has stuck.
        </Empty>
      }
    />
  )
}
