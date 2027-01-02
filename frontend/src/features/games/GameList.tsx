import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, navigate, useRoute } from '../../router'
import { Button, Empty, Icon, Tabs } from '../../ui'
import { rememberList } from './lastList'
import { SOURCES, SPEEDS, day, type GameSummary, type Source } from './api'

const OUTCOMES = { win: { letter: 'W', label: 'Won' }, draw: { letter: 'D', label: 'Drawn' }, loss: { letter: 'L', label: 'Lost' } }
const PAGE = 60 // rows drawn at a time, so a long list opens at once
const ROW = 50 // the least a row's height comes to, in pixels

const RESULTS = [
  { id: 'all', label: 'All' }, { id: 'win', label: 'Won' }, { id: 'draw', label: 'Drawn' }, { id: 'loss', label: 'Lost' },
] as const
const COLOURS = [{ id: 'both', label: 'Either colour' }, { id: 'white', label: 'White' }, { id: 'black', label: 'Black' }] as const
// How much help there was, in games played here.
const MODES = [{ id: 'coached', label: 'Coached' }, { id: 'graded', label: 'Graded' }, { id: 'unassisted', label: 'Unassisted' }] as const

/** The biggest first, or the smallest; games without the number go last either way. */
const by = (value: (g: GameSummary) => number | null, sign: 1 | -1) => (a: GameSummary, b: GameSummary) => {
  const [x, y] = [value(a), value(b)]
  if (x === null || y === null) return Number(x === null) - Number(y === null)
  return sign * (x - y)
}
// They come newest first already.
const SORTS: { id: string; label: string; compare: ((a: GameSummary, b: GameSummary) => number) | null }[] = [
  { id: 'newest', label: 'Newest first', compare: null },
  { id: 'best', label: 'Most accurate first', compare: by((g) => g.accuracy, -1) },
  { id: 'worst', label: 'Least accurate first', compare: by((g) => g.accuracy, 1) },
  { id: 'rating', label: 'Strongest opponent first', compare: by((g) => g.opponent_rating, -1) },
]

/** The opening's name, or what there is instead of one. */
const openingOf = (g: GameSummary) => (g.set_position ? 'From a set position' : g.opening)

/** Every game, narrowed down by what's in the address (so coming back from a review finds the same list). */
export function GameList({ games, drawnTo = 0 }: { games: GameSummary[]; drawnTo?: number }) {
  const { query } = useRoute()
  const text = query.get('q') ?? ''
  const result = query.get('result') ?? 'all'
  const colour = query.get('as') ?? 'both'
  const from = query.get('from') ?? 'all'
  const speed = query.get('speed') ?? 'any'
  const mode = query.get('mode') ?? 'any'
  const sort = SORTS.find((s) => s.id === query.get('sort')) ?? SORTS[0]
  const narrow = (name: string, value: string, nothing: string) => {
    const next = new URLSearchParams(query)
    if (value === nothing) next.delete(name)
    else next.set(name, value)
    navigate(`/analyse/games${next.size ? `?${next}` : ''}`, { replace: true })
  }

  useEffect(() => rememberList(query), [query])

  const found = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean)
    const some = games.filter(
      (g) =>
        (result === 'all' || g.outcome === result) && (colour === 'both' || g.color === colour) && (from === 'all' || g.source === from) &&
        (speed === 'any' || g.speed === speed) && (mode === 'any' || g.mode === mode) &&
        words.every((w) => `${g.opponent} ${openingOf(g) ?? ''}`.toLowerCase().includes(w)),
    )
    return sort.compare ? some.sort(sort.compare) : some
  }, [games, text, result, colour, from, speed, mode, sort])

  // Coming back to a list that was scrolled a long way down (`drawnTo`), there has to be that much of it.
  const [drawn, setDrawn] = useState(PAGE + Math.ceil(drawnTo / ROW))
  const narrowed = `${text}|${result}|${colour}|${from}|${speed}|${mode}|${sort.id}`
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
  // One that's chosen is always there, or it couldn't be taken off.
  const speeds = SPEEDS.filter((s) => s.id === speed || games.some((g) => g.speed === s.id))
  const modes = MODES.filter((m) => m.id === mode || games.some((g) => g.mode === m.id))
  const filtered = result !== 'all' || colour !== 'both' || from !== 'all' || speed !== 'any' || mode !== 'any' || text !== ''
  return (
    <>
      <div className="games-filters games-narrow">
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
        {(speeds.length > 1 || speed !== 'any') && (
          <select value={speed} onChange={(e) => narrow('speed', e.target.value, 'any')} aria-label="How fast the game was">
            <option value="any">Any speed</option>
            {speeds.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        )}
        {(modes.length > 1 || mode !== 'any') && (
          <select value={mode} onChange={(e) => narrow('mode', e.target.value, 'any')} aria-label="How much help you had">
            <option value="any">Any help</option>
            {modes.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        )}
        <select value={sort.id} onChange={(e) => narrow('sort', e.target.value, 'newest')} aria-label="Order">
          {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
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
        <span className="games-opening">{openingOf(g) ?? 'No named opening'}</span>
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
