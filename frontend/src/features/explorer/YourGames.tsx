import { useEffect, useRef, useState } from 'react'
import { api, type OwnGames, type Tally } from '../../api'
import { moveLabel } from '../../board/game'
import { Link } from '../../router'
import { Failed } from '../../ui'
import type { OpeningSide } from './useOpenings'

const OUTCOMES = { win: 'won', draw: 'drawn', loss: 'lost' }
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

/** What the student's own games did in the position after `moves`, when they had `side`. */
export function YourGames({ moves, side, onPlay, onHover }: {
  moves: string[]
  side: OpeningSide
  onPlay: (uci: string) => void
  onHover: (uci: string | null) => void
}) {
  const key = `${side}|${moves.join(',')}`
  const known = useRef(new Map<string, OwnGames>())
  const [, arrived] = useState(0)
  const [failed, setFailed] = useState<{ key: string; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (known.current.has(key)) return
    const controller = new AbortController()
    api.openings.mine(moves, side, controller.signal).then(
      (found) => {
        known.current.set(key, found)
        arrived((n) => n + 1)
      },
      (e: Error) => {
        if (!controller.signal.aborted) setFailed({ key, error: e.message })
      },
    )
    return () => controller.abort()
  }, [key, tries])

  const found = known.current.get(key)
  const retry = () => {
    setFailed(null)
    setTries((n) => n + 1)
  }
  return (
    <section aria-label="Your games">
      <h3 className="opening-group">Your games as {side === 'white' ? 'White' : 'Black'}</h3>
      {!found ? (
        failed?.key === key ? <Failed error={failed.error} onRetry={retry} /> : <p className="muted">Loading…</p>
      ) : !found.counted ? (
        <p className="muted">Your games are only looked up for their first 30 moves.</p>
      ) : found.games === 0 ? (
        <p className="muted">No games of yours reach this position.</p>
      ) : (
        <>
          <p className="muted">
            {count(found.games)} of yours {found.games === 1 ? 'reaches' : 'reach'} this position: {results(found)}.
          </p>
          <ol className="opening-list book-moves">
            {found.moves.map((m) => (
              <li key={m.uci}>
                <button
                  type="button"
                  className="opening-item"
                  onClick={() => onPlay(m.uci)}
                  onMouseEnter={() => onHover(m.uci)}
                  onMouseLeave={() => onHover(null)}
                  onFocus={() => onHover(m.uci)}
                  onBlur={() => onHover(null)}
                >
                  <strong>{moveLabel(moves.length, m.san)}</strong>
                  <span>{results(m)}</span>
                  <span className="muted">{count(m.games)}</span>
                  <Bar tally={m} />
                </button>
              </li>
            ))}
          </ol>
          <ul className="own-games">
            {found.recent.map((g) => (
              <li key={g.id}>
                <Link to={`/analyse/games/${g.id}?at=${g.ply}`}>{g.opponent}</Link>
                <span className="muted">
                  {[g.outcome && OUTCOMES[g.outcome], g.played_at && day(g.played_at)].filter(Boolean).join(' · ')}
                </span>
              </li>
            ))}
          </ul>
          {found.games > found.recent.length && <p className="muted">These are the latest {found.recent.length}.</p>}
        </>
      )}
    </section>
  )
}

const count = (games: number) => `${games} game${games === 1 ? '' : 's'}`

function results({ wins, draws, losses }: Tally): string {
  const parts = [wins && `${wins} won`, draws && `${draws} drawn`, losses && `${losses} lost`].filter(Boolean)
  return parts.join(', ') || 'no result'
}

/** Won, drawn and lost as shares of a line. The numbers are beside it in words. */
function Bar({ tally: { wins, draws, losses } }: { tally: Tally }) {
  if (wins + draws + losses === 0) return null
  return (
    <span className="own-bar" aria-hidden>
      <i className="won" style={{ flexGrow: wins }} />
      <i className="drawn" style={{ flexGrow: draws }} />
      <i className="lost" style={{ flexGrow: losses }} />
    </span>
  )
}
