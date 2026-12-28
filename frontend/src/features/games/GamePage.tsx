import { useCallback, useEffect, useRef, useState } from 'react'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, sans, squaresOf, startOf } from '../../board/game'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { Moves } from '../../review/Moves'
import { ReviewStage } from '../../review/ReviewStage'
import '../../review/review.css'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Empty, Loading, Page, ProgressBar } from '../../ui'
import { SOURCES, day, games, type FullGame } from './api'
import { lastList } from './lastList'
import { QueueFailed } from './QueueCard'
import { useQueue, type QueueState } from './useQueue'

/** What the game's PGN says about it. */
function headersOf(game: FullGame): Record<string, string | null> {
  const mine = game.color === 'white'
  const played = game.played_at ? new Date(game.played_at) : null
  const two = (n: number) => String(n).padStart(2, '0')
  return {
    White: mine ? 'You' : game.opponent,
    Black: mine ? game.opponent : 'You',
    [mine ? 'BlackElo' : 'WhiteElo']: game.opponent_rating === null ? null : String(game.opponent_rating),
    Date: played && `${played.getFullYear()}.${two(played.getMonth() + 1)}.${two(played.getDate())}`,
    Result: game.outcome && (game.outcome === 'draw' ? '1/2-1/2' : (game.outcome === 'win') === mine ? '1-0' : '0-1'),
    Site: game.url,
  }
}

const back = () => ({ to: lastList(), label: 'Your games' })

/** One game: its review, or the game itself while the coach is still going over it. */
export function GamePage({ id }: { id: string }) {
  const { query } = useRoute()
  // The address follows the move on the board, so coming back or reloading opens it there. Not at every step: holding a
  // key down makes dozens a second, and browsers refuse that many.
  const address = (ply: number) => `/analyse/games/${encodeURIComponent(id)}?at=${ply}`
  const settling = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(settling.current), [])
  const onMove = (ply: number) => {
    window.clearTimeout(settling.current)
    settling.current = window.setTimeout(() => navigate(address(ply), { replace: true }), 200)
  }
  const [game, setGame] = useState<FullGame | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(
    (signal?: AbortSignal) =>
      games.get(id, signal).then(setGame, (e: Error) => {
        if (!signal?.aborted) setError(e.message)
      }),
    [id],
  )
  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [load])

  if (error) {
    const retry = () => {
      setError(null)
      void load()
    }
    return (
      <Page title="Game review" back={back()}>
        <Empty
          icon="search" title="We can't open that game"
          action={
            <div className="games-row-buttons">
              <Button variant="primary" to={lastList()}>Your games</Button>
              <Button icon="refresh" onClick={retry}>Try again</Button>
            </div>
          }
        >
          {error}
        </Empty>
      </Page>
    )
  }
  if (!game) return <Loading />
  const subtitle = `${day(game.played_at)} · ${SOURCES[game.source]}`
  // One brought in from a set position has a snapshot, for its `fen`, before there's a grade in it.
  if (game.status === 'waiting' || !game.snapshot?.plies.some((p) => p.grade)) return <Waiting game={game} subtitle={subtitle} onDone={() => void load()} />
  // ?move= is a link to a mistake, which opens beside the better move; ?at= is only a place in the game.
  const linked = query.get('move')
  const start = linked ?? query.get('at')
  return (
    <ReviewStage
      title={`You and ${game.opponent}${game.opponent_rating ? ` (${game.opponent_rating})` : ''}`}
      review={game.snapshot}
      report={game.report}
      subtitle={subtitle}
      back={back()}
      start={start ? Number(start) : undefined}
      startWithBest={linked !== null}
      // Kept with the game so the next look doesn't wait for them. If that fails they're worked out again then.
      onLead={(grades) => void games.keepGiven(id, grades).catch(() => {})}
      onMove={onMove}
      address={address}
      headers={headersOf(game)}
      link={game.url && (game.source === 'chess.com' || game.source === 'lichess') ? { href: game.url, label: `See it on ${SOURCES[game.source]}` } : null}
      actions={<><GuessIt id={id} side={game.color} /><Delete id={id} /></>}
    />
  )
}

/** Deleting can't be undone, so it takes a second click. */
/** The way in to going through the game again, guessing one side's moves (features/guess). */
function GuessIt({ id, side }: { id: string; side: 'white' | 'black' }) {
  return (
    <Button
      size="small" variant="quiet" icon="bubble" to={`/analyse/guess/${encodeURIComponent(id)}?side=${side}`} aria-label="Guess the moves"
      title="Go through this game again, guessing the moves before you see them"
    >
      {/* On a phone the picture alone: the title needs the room. */}
      <span className="games-guess-label">Guess the moves</span>
    </Button>
  )
}

function Delete({ id }: { id: string }) {
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<string | null>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const remove = () => {
    setBusy(true)
    setFailed(null)
    games.remove(id).then(
      () => alive.current && navigate(lastList(), { replace: true }),
      (e: Error) => {
        if (!alive.current) return
        setBusy(false)
        setFailed(e.message)
      },
    )
  }
  if (!sure) {
    return <Button variant="quiet" icon="trash" title="Delete this game" aria-label="Delete this game" onClick={() => setSure(true)} />
  }
  return (
    <span className="games-delete">
      {failed && <span className="games-failed" role="alert">That didn't work. {failed}</span>}
      <Button size="small" variant="danger" disabled={busy} onClick={remove}>{failed ? 'Try again' : 'Delete'}</Button>
      <Button
        size="small" disabled={busy}
        onClick={() => {
          setSure(false)
          setFailed(null)
        }}
      >
        Keep
      </Button>
    </span>
  )
}

/** A game that hasn't been analysed. Opening it puts it first in line. */
function Waiting({ game, subtitle, onDone }: { game: FullGame; subtitle: string; onDone: () => void }) {
  const [at, setAt] = useState(game.uci.length)
  const queue = useQueue()
  const { change } = queue
  useEffect(() => {
    void change({ first: game.id })
  }, [change, game.id])
  // Each time the queue is heard from, see whether this one is done.
  const mine = queue.queue?.current?.id === game.id
  useEffect(() => {
    if (queue.queue && !mine) onDone()
    // Only when there's news.
  }, [queue.queue?.waiting, mine])
  useMoveKeys({
    back: () => setAt((n) => Math.max(0, n - 1)),
    forward: () => setAt((n) => Math.min(game.uci.length, n + 1)),
    first: () => setAt(0),
    last: () => setAt(game.uci.length),
  })
  const fen = game.snapshot?.fen
  const opening = fen ? 'From a set position' : game.opening
  const last = at > 0 ? squaresOf(game.uci[at - 1]) : null
  return (
    <BoardStage
      title={`You and ${game.opponent}`}
      back={back()}
      meta={<><span>{subtitle}</span>{opening && <span className="opening-name">{opening}</span>}</>}
      actions={<><GuessIt id={game.id} side={game.color} /><Delete id={game.id} /></>}
      board={{
        game: gameFrom(game.uci.slice(0, at), fen), orientation: game.color, interactive: false, userColor: 'w', lastMove: last, badge: null,
        arrows: [], onMove: () => {}, animate: false,
      }}
      taken={!fen}
    >
      {game.result && <h2>{game.result}</h2>}
      <Progress queue={queue} id={game.id} skipped={game.status === 'failed'} />
      <Moves start={startOf(fen)} plies={sans(game.uci, fen).map((san) => ({ san, grade: null }))} current={at} onSelect={setAt} />
      <StepButtons at={at} of={game.uci.length} onStep={setAt} />
    </BoardStage>
  )
}

function Progress({ queue: { queue, change, failed }, id, skipped }: {
  queue: QueueState
  id: string
  /** It was tried, and didn't work. */
  skipped: boolean
}) {
  if (failed) return <QueueFailed failed={failed} />
  if (!queue) return <Loading what="One moment…" />
  const now = queue.current?.id === id ? queue.current : null
  // Others may be waiting, but this one isn't any more.
  if ((skipped && !now) || (queue.problem && queue.waiting === 0)) {
    return (
      <Callout tone="bad" title="That didn't work">
        <p>{queue.problem ?? "This game couldn't be analysed, so it was skipped."}</p>
        <Button size="small" icon="refresh" onClick={() => void change({ first: id })}>Try again</Button>
      </Callout>
    )
  }
  if (queue.paused) {
    return (
      <Callout tone="accent" title="Going over games is paused">
        <Button size="small" variant="primary" icon="start" onClick={() => void change({ paused: false })}>Carry on</Button>
      </Callout>
    )
  }
  return (
    <Callout tone="info" title="The coach is going over this game">
      <p>
        {queue.state === 'aside' ? 'It starts as soon as the engine is free.'
          : now ? `Looking at move ${now.move} of ${now.of}. The review opens when it's ready.` : "It's next in line."}
      </p>
      <ProgressBar value={now ? now.move / Math.max(1, now.of) : 0} label="Moves looked at" />
    </Callout>
  )
}
