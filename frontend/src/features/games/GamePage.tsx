import { useCallback, useEffect, useRef, useState } from 'react'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, sans, squaresOf } from '../../board/game'
import { Moves, StepButtons } from '../../review/Moves'
import { ReviewStage } from '../../review/ReviewStage'
import '../../review/review.css'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Empty, Loading, Page, ProgressBar } from '../../ui'
import { isTyping } from '../../ui/keys'
import { SOURCES, day, games, type FullGame } from './api'
import { lastList } from './lastList'
import { QueueFailed } from './QueueCard'
import { useQueue, type QueueState } from './useQueue'

const back = () => ({ to: lastList(), label: 'Your games' })

/** One game: its review, or the game itself while the coach is still going over it. */
export function GamePage({ id }: { id: string }) {
  const { query } = useRoute()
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
  if (!game.snapshot || game.status === 'waiting') return <Waiting game={game} subtitle={subtitle} onDone={() => void load()} />
  return (
    <ReviewStage
      title={`You and ${game.opponent}${game.opponent_rating ? ` (${game.opponent_rating})` : ''}`}
      review={game.snapshot}
      report={game.report}
      subtitle={subtitle}
      back={back()}
      start={Number(query.get('move')) || undefined}
      actions={<Delete id={id} />}
    />
  )
}

/** Deleting can't be undone, so it takes a second click. */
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
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e)) return
      if (e.key === 'ArrowLeft') setAt((n) => Math.max(0, n - 1))
      else if (e.key === 'ArrowRight') setAt((n) => Math.min(game.uci.length, n + 1))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [game.uci.length])
  const last = at > 0 ? squaresOf(game.uci[at - 1]) : null
  return (
    <BoardStage
      title={`You and ${game.opponent}`}
      back={back()}
      meta={<><span>{subtitle}</span>{game.opening && <span className="opening-name">{game.opening}</span>}</>}
      actions={<Delete id={game.id} />}
      board={{
        game: gameFrom(game.uci.slice(0, at)), orientation: game.color, interactive: false, userColor: 'w', lastMove: last, badge: null,
        arrows: [], onMove: () => {}, animate: false,
      }}
    >
      {game.result && <h2>{game.result}</h2>}
      <Progress queue={queue} id={game.id} />
      <Moves plies={sans(game.uci).map((san) => ({ san, grade: null }))} current={at} onSelect={setAt} />
      <StepButtons at={at} of={game.uci.length} onStep={setAt} />
    </BoardStage>
  )
}

function Progress({ queue: { queue, change, failed }, id }: { queue: QueueState; id: string }) {
  if (failed) return <QueueFailed failed={failed} />
  if (!queue) return <Loading what="One moment…" />
  if (queue.paused) {
    return (
      <Callout tone="accent" title="Going over games is paused">
        <Button size="small" variant="primary" icon="start" onClick={() => void change({ paused: false })}>Carry on</Button>
      </Callout>
    )
  }
  if (queue.problem && queue.waiting === 0) {
    return (
      <Callout tone="bad" title="That didn't work">
        <p>{queue.problem}</p>
        <Button size="small" icon="refresh" onClick={() => void change({ first: id })}>Try again</Button>
      </Callout>
    )
  }
  const now = queue.current?.id === id ? queue.current : null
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
