import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, navigate, useRoute } from '../../router'
import { Button, Empty, Icon, Tabs } from '../../ui'
import { rememberList } from './lastList'
import { SOURCES, day, type GameSummary, type Source } from './api'

const OUTCOMES = { win: { letter: 'W', label: 'Won' }, draw: { letter: 'D', label: 'Drawn' }, loss: { letter: 'L', label: 'Lost' } }
const PAGE = 60 // rows drawn at a time, so a long list opens at once
const ROW = 50 // the least a row's height comes to, in pixels

const RESULTS = [
  { id: 'all', label: 'All' }, { id: 'win', label: 'Won' }, { id: 'draw', label: 'Drawn' }, { id: 'loss', label: 'Lost' },
] as const
const COLOURS = [{ id: 'both', label: 'Either colour' }, { id: 'white', label: 'White' }, { id: 'black', label: 'Black' }] as const

/** Every game, narrowed down by what's in the address (so coming back from a review finds the same list). */
export function GameList({ games, drawnTo = 0 }: { games: GameSummary[]; drawnTo?: number }) {
  const { query } = useRoute()
  const text = query.get('q') ?? ''
  const result = query.get('result') ?? 'all'
  const colour = query.get('as') ?? 'both'
  const from = query.get('from') ?? 'all'
  const narrow = (name: string, value: string, nothing: string) => {
    const next = new URLSearchParams(query)
    if (value === nothing) next.delete(name)
    else next.set(name, value)
    navigate(`/analyse/games${next.size ? `?${next}` : ''}`, { replace: true })
  }

  useEffect(() => rememberList(query), [query])

  const found = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean)
    return games.filter(
      (g) =>
        (result === 'all' || g.outcome === result) && (colour === 'both' || g.color === colour) && (from === 'all' || g.source === from) &&
        words.every((w) => `${g.opponent} ${g.opening ?? ''}`.toLowerCase().includes(w)),
    )
  }, [games, text, result, colour, from])

  // Coming back to a list that was scrolled a long way down (`drawnTo`), there has to be that much of it.
  const [drawn, setDrawn] = useState(PAGE + Math.ceil(drawnTo / ROW))
  const narrowed = `${text}|${result}|${colour}|${from}`
  const before = useRef(narrowed)
  useEffect(() => {
    if (before.current !== narrowed) setDrawn(PAGE)
    before.current = narrowed
  }, [narrowed])
  const more = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!more.current) return
    const watcher = new IntersectionObserver(([e]) => e.isIntersecting && setDrawn((n) => n + PAGE), { rootMargin: '600px' })
    watcher.observe(more.current)
    return () => watcher.disconnect()
  }, [drawn, found])

  const sources = (Object.keys(SOURCES) as Source[]).filter((s) => games.some((g) => g.source === s))
  const filtered = result !== 'all' || colour !== 'both' || from !== 'all' || text !== ''
  return (
    <>
      <div className="games-filters">
        <input
          type="search" placeholder="Opponent or opening" aria-label="Find by opponent or opening" value={text}
          onChange={(e) => narrow('q', e.target.value, '')}
        />
        <Tabs options={[...RESULTS]} value={result as 'all'} onChange={(id) => narrow('result', id, 'all')} label="Result" />
        <select value={colour} onChange={(e) => narrow('as', e.target.value, 'both')} aria-label="Colour you played">
          {COLOURS.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
        {sources.length > 1 && (
          <select value={from} onChange={(e) => narrow('from', e.target.value, 'all')} aria-label="Where it's from">
            <option value="all">From anywhere</option>
            {sources.map((s) => <option key={s} value={s}>{SOURCES[s]}</option>)}
          </select>
        )}
        <span className="muted" role="status">{found.length} {found.length === 1 ? 'game' : 'games'}</span>
      </div>
      {found.length === 0 ? (
        <Empty
          icon="search" title="No games like that"
          action={filtered && <Button onClick={() => navigate('/analyse/games', { replace: true })}>Show all games</Button>}
        >
          Try fewer filters.
        </Empty>
      ) : (
        <ul className="games-list">
          {found.slice(0, drawn).map((g) => <Row key={g.id} game={g} />)}
        </ul>
      )}
      {found.length > drawn && <div ref={more} className="games-more" />}
    </>
  )
}

function Row({ game: g }: { game: GameSummary }) {
  const outcome = g.outcome ? OUTCOMES[g.outcome] : null
  return (
    <li>
      <Link to={`/analyse/games/${g.id}`} className="games-row">
        <span className={`games-outcome ${g.outcome ?? ''}`} title={outcome?.label ?? 'No result'} aria-label={outcome?.label ?? 'No result'}>
          {outcome?.letter ?? '–'}
        </span>
        <span className="games-who">
          <i className={`games-side ${g.color}`} title={`You were ${g.color === 'white' ? 'White' : 'Black'}`} />
          <strong>{g.opponent}</strong>
          {g.opponent_rating !== null && <span className="muted">{g.opponent_rating}</span>}
        </span>
        <span className="games-opening">{g.opening ?? 'No named opening'}</span>
        <span className="games-accuracy">
          {g.status === 'done'
            ? g.accuracy === null ? '–' : <><b>{Math.round(g.accuracy)}%</b> <small>accuracy</small></>
            : <Waiting status={g.status} />}
        </span>
        <span className="games-when">{day(g.played_at)} · {SOURCES[g.source]}</span>
        <Icon name="right" />
      </Link>
    </li>
  )
}

function Waiting({ status }: { status: GameSummary['status'] }) {
  return status === 'waiting'
    ? <small className="games-waiting"><Icon name="clock" /> Waiting</small>
    : <small className="games-waiting">Not gone over</small>
}
