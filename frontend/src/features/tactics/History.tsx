import { useEffect, useRef, useState } from 'react'
import { navigate, useRoute } from '../../router'
import { Button, Empty, Failed, Loading, Page, Tabs } from '../../ui'
import { tactics, type HistoryEntry, type Mode } from './api'
import { PuzzleCard } from './MissedPuzzles'

type Only = 'all' | 'missed' | 'solved'
const FILTERS: { id: Only; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'missed', label: 'Missed' },
  { id: 'solved', label: 'Solved' },
]
const MODES: Record<Mode, string> = { rated: 'Rated', theme: 'Practice', survival: 'Survival', sprint: 'Sprint' }
/** How many are fetched at a time. */
const PAGE = 48

/** Every puzzle that has been answered, the last one first. Each opens to try again. */
export function History() {
  const { query } = useRoute()
  const only = FILTERS.find((f) => f.id === query.get('only'))?.id ?? 'all'
  const [found, setFound] = useState<{ total: number; entries: HistoryEntry[] } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const asking = useRef(0)
  const load = (before: HistoryEntry[]) => {
    const mine = ++asking.current
    setError(null)
    setBusy(true)
    tactics.history(only === 'all' ? null : only, before.length, PAGE).then(
      ({ total, entries }) => {
        if (mine !== asking.current) return
        setBusy(false)
        setFound({ total, entries: [...before, ...entries] })
      },
      (e: Error) => {
        if (mine !== asking.current) return
        setBusy(false)
        setError(e.message)
      },
    )
  }
  useEffect(() => {
    setFound(null)
    load([])
  }, [only])

  return (
    <Page
      title="Puzzles you’ve done" back={{ to: '/tactics', label: 'Tactics' }}
      intro="The last one first. Open one to try it again."
    >
      <div className="tactics-filter">
        <Tabs
          label="Which puzzles" options={FILTERS} value={only}
          onChange={(id) => navigate(`/tactics/history${id === 'all' ? '' : `?only=${id}`}`, { replace: true })}
        />
      </div>
      {found?.entries.length ? (
        <div className="tactics-missed">
          {found.entries.map((entry, i) => (
            <PuzzleCard key={`${entry.at}${i}`} puzzle={entry.puzzle} ok={entry.ok}>
              <span className="muted">{when(entry.at)}{entry.mode && `, ${MODES[entry.mode]}`}{entry.hinted && ', found with a hint'}{entry.calculated && ', whole line seen in advance'}</span>
            </PuzzleCard>
          ))}
        </div>
      ) : found && (
        <Empty icon="target" title="None yet" action={<Button variant="primary" to="/tactics/rated">Solve puzzles</Button>}>
          The puzzles you {only === 'all' ? 'answer' : only === 'missed' ? 'miss' : 'solve'} are kept here.
        </Empty>
      )}
      {error ? <Failed error={error} onRetry={() => load(found?.entries ?? [])} /> : !found && <Loading />}
      {found && !error && found.entries.length < found.total && (
        <div className="tactics-buttons">
          <Button onClick={() => load(found.entries)} disabled={busy}>{busy ? 'Loading…' : 'Show more'}</Button>
        </div>
      )}
    </Page>
  )
}

const when = (at: string) => new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
