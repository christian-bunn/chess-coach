import { useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import type { Side } from '../../board/game'
import { navigate } from '../../router'
import { Button, Callout, Card, Failed, Page, Tabs } from '../../ui'
import { games, type ImportOutcome, type Site, type Speed } from './api'
import { QueueCard } from './QueueCard'
import { useQueue } from './useQueue'

type Way = Site | 'pgn'
const WAYS: { id: Way; label: string }[] = [
  { id: 'chess.com', label: 'Chess.com' }, { id: 'lichess', label: 'Lichess' }, { id: 'pgn', label: 'PGN' },
]
const NAMES: Record<Site, string> = { 'chess.com': 'Chess.com', lichess: 'Lichess' }
const SPEEDS: { id: Speed; label: string }[] = [
  { id: 'rapid', label: 'Rapid' }, { id: 'blitz', label: 'Blitz' }, { id: 'bullet', label: 'Bullet' },
  { id: 'classical', label: 'Classical' }, { id: 'daily', label: 'Daily' },
]
const BIGGEST_FILE = 5_000_000

/** Bringing in games from elsewhere, to be gone over in the background. */
export function ImportGames() {
  const queue = useQueue()
  const accounts = queue.queue?.accounts
  const [way, setWay] = useState<Way>('chess.com')
  const [username, setUsername] = useState('')
  const [limit, setLimit] = useState(50)
  const [speeds, setSpeeds] = useState<Speed[]>(['rapid', 'blitz', 'classical', 'daily'])
  const [pgn, setPgn] = useState('')
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [outcome, setOutcome] = useState<ImportOutcome | null>(null)
  const [error, setError] = useState<string | null>(null)
  const file = useRef<HTMLInputElement>(null)

  // The name used last time, until they type another.
  useEffect(() => {
    if (way !== 'pgn') setUsername(accounts?.[way] ?? '')
  }, [way, accounts?.[way as Site]])

  const run = async (bring: () => Promise<ImportOutcome>) => {
    setBusy(true)
    setError(null)
    setOutcome(null)
    try {
      setOutcome(await bring())
      void queue.refresh()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    void run(() => (way === 'pgn' ? games.importPgn(pgn) : games.importFrom(way, username, limit, speeds)))
  }
  const read = async (chosen: File | undefined) => {
    if (!chosen) return
    if (chosen.size > BIGGEST_FILE) {
      setError("That file's too big to read at once. Try one with fewer games in it.")
      return
    }
    const text = await chosen.text()
    setPgn(text)
    await run(() => games.importPgn(text))
  }
  const drop = (e: DragEvent) => {
    e.preventDefault()
    setOver(false)
    void read(e.dataTransfer.files[0])
  }

  const site = way === 'pgn' ? null : way
  const ready = !busy && (site ? username.trim().length > 1 && speeds.length > 0 : pgn.trim() !== '')
  return (
    <Page
      title="Bring in your games" back={{ to: '/analyse/games', label: 'Your games' }}
      intro="The coach goes over each one in the background, then shows you what keeps costing you games."
    >
      <Card className="games-import">
        <Tabs options={WAYS} value={way} onChange={(id) => { setWay(id); setError(null); setOutcome(null) }} label="Where from" />
        <form onSubmit={submit}>
          {site ? (
            <>
              <div className="games-fields">
                <label>
                  Your {NAMES[site]} username
                  <input
                    type="text" value={username} onChange={(e) => setUsername(e.target.value)} maxLength={30}
                    autoComplete="off" autoCapitalize="off" autoCorrect="off" spellCheck={false}
                  />
                </label>
                <label>
                  How many
                  <select value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
                    {[20, 50, 100, 200].map((n) => <option key={n} value={n}>The latest {n}</option>)}
                  </select>
                </label>
              </div>
              <fieldset>
                <legend>Which games</legend>
                {SPEEDS.filter((s) => site !== 'chess.com' || s.id !== 'classical').map((s) => (
                  <label key={s.id} className="games-tick">
                    <input
                      type="checkbox" checked={speeds.includes(s.id)}
                      onChange={(e) => setSpeeds((all) => (e.target.checked ? [...all, s.id] : all.filter((x) => x !== s.id)))}
                    />
                    {s.label}
                  </label>
                ))}
              </fieldset>
              <Button type="submit" variant="primary" size="large" icon="download" disabled={!ready}>
                {busy ? `Asking ${NAMES[site]}…` : 'Get my games'}
              </Button>
              <p className="muted">
                This asks {NAMES[site]} for the games of that username. Nothing else is sent, and the games are kept only on this computer.
              </p>
            </>
          ) : (
            <>
              <label
                className={`games-drop ${over ? 'over' : ''}`}
                onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}
              >
                Paste one or more games, or drop a PGN file here
                <textarea
                  rows={8} value={pgn} onChange={(e) => setPgn(e.target.value)} spellCheck={false}
                  placeholder={'[White "You"]\n[Black "A friend"]\n\n1. e4 e5 2. Nf3 Nc6 …'}
                />
              </label>
              <div className="games-row-buttons">
                <Button type="submit" variant="primary" size="large" icon="plus" disabled={!ready}>{busy ? 'Reading…' : 'Add these games'}</Button>
                <Button size="large" icon="upload" disabled={busy} onClick={() => file.current?.click()}>Choose a file</Button>
                <input
                  ref={file} type="file" accept=".pgn,.txt,text/plain" hidden
                  onChange={(e) => { void read(e.target.files?.[0]); e.target.value = '' }}
                />
              </div>
              <p className="muted">PGN is the usual way to save a chess game as text. It stays on this computer.</p>
            </>
          )}
        </form>
        {error && <Failed error={error} />}
        {outcome && <Outcome outcome={outcome} busy={busy} onWhose={(whose) => void run(() => games.importPgn(pgn, whose))} />}
      </Card>
      <QueueCard {...queue} />
      {queue.queue && (
        <div className="setting-row">
          <div>
            <strong>Practise mistakes from these games</strong>
            <p className="muted">
              The clearest ones become puzzles in “Your mistakes”: up to {queue.queue.puzzle_limits.game} from a game, and no more
              once {queue.queue.puzzle_limits.untried} are waiting for you.
            </p>
          </div>
          <button
            type="button" className="switch" role="switch" aria-checked={queue.queue.puzzles} aria-label="Practise mistakes from these games"
            onClick={() => void queue.change({ puzzles: !queue.queue!.puzzles })}
          >
            <span />
          </button>
        </div>
      )}
    </Page>
  )
}

function Outcome({ outcome, busy, onWhose }: { outcome: ImportOutcome; busy: boolean; onWhose: (whose: { color?: Side; me?: string }) => void }) {
  const { added, unclear, text } = outcome
  if (unclear.length > 0) {
    const [first] = unclear
    const same = unclear.every((g) => g.white === first.white && g.black === first.black)
    // One game: which side. Several: which name.
    const names = [...new Set(unclear.flatMap((g) => [g.white, g.black]))].filter((n) => n !== 'White' && n !== 'Black').slice(0, 8)
    return (
      <Callout tone="accent" title="Which one were you?">
        <p>{added > 0 && `${text} `}We can't tell from the names.</p>
        <div className="games-row-buttons">
          {same || names.length === 0 ? (
            <>
              <Button size="small" disabled={busy} onClick={() => onWhose({ color: 'white' })}>White{first.white !== 'White' && `: ${first.white}`}</Button>
              <Button size="small" disabled={busy} onClick={() => onWhose({ color: 'black' })}>Black{first.black !== 'Black' && `: ${first.black}`}</Button>
            </>
          ) : (
            names.map((name) => <Button key={name} size="small" disabled={busy} onClick={() => onWhose({ me: name })}>{name}</Button>)
          )}
        </div>
      </Callout>
    )
  }
  return (
    <Callout tone={added > 0 ? 'good' : 'info'} title={added > 0 ? 'They’re in' : 'Nothing new'}>
      <p>{text}</p>
      <Button size="small" icon="forward" onClick={() => navigate('/analyse/games')}>See your games</Button>
    </Callout>
  )
}
