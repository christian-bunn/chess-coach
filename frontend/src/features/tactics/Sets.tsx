import { useMemo, useState } from 'react'
import { Button, Empty } from '../../ui'
import { tactics, type FullPuzzle } from './api'
import { setOf } from './MissedPuzzles'
import { Trainer, type Source } from './Trainer'

/** How many missed puzzles make a sitting: MISSED in backend/app/routes/tactics.py. */
const SITTING = 10
const key = (name: string) => `${name}-${new Date().toDateString()}`

/** A list of puzzles to go through, fetched once. Picked up again, it goes on with the ones that weren't answered. */
function listSource(fetch: () => Promise<FullPuzzle[]>, most = Infinity): Source {
  let list: FullPuzzle[] = []
  let total: number | undefined
  return {
    first: async (done) => {
      const left = (await fetch()).filter((p) => !done.includes(p.id))
      list = left.slice(0, Math.max(0, most - done.length))
      total = done.length + list.length
      return list[0] ?? null
    },
    total: () => total,
    answer: async (puzzle, answer) => {
      const recorded = await tactics.result(puzzle.id, 'theme', answer)
      return { ...recorded, next: list[list.indexOf(puzzle) + 1] ?? null }
    },
  }
}

/** Particular puzzles again: the ones missed in a Survival, a Sprint or a set. */
export function PuzzleSet({ ids }: { ids: string[] }) {
  const all = ids.join(',')
  const [round, setRound] = useState(0)
  const source = useMemo(() => listSource(() => tactics.puzzles(all.split(',').filter(Boolean))), [all, round])
  return (
    <Trainer
      key={`${all}#${round}`} title="Another look" source={source}
      // One by itself just opens again.
      keep={ids.length > 1 ? key(`set-${all}`) : undefined}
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
  const source = useMemo(() => listSource(tactics.missed, SITTING), [])
  return (
    <Trainer
      title="Puzzles you missed" source={source} more keep={key('missed')}
      empty={
        <Empty icon="check" title="All caught up" action={<Button variant="primary" to="/tactics/rated">Solve new ones</Button>}>
          A puzzle you miss comes back here the next day, then again later on, until it has stuck.
        </Empty>
      }
    />
  )
}

/** The puzzle of the day, by itself. */
export function Daily() {
  const source = useMemo(() => listSource(async () => [(await tactics.daily()).puzzle]), [])
  return (
    <Trainer
      title="Puzzle of the day" source={source}
      empty={<Empty icon="target" title="No puzzle today">The puzzle file seems to be missing.</Empty>}
    />
  )
}
