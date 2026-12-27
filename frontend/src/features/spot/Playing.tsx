import { useEffect, useMemo, useRef, useState } from 'react'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf, startOf, type Side } from '../../board/game'
import { formatEval } from '../../board/grades'
import { analyseAddress } from '../../board/links'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { Button, Callout, Failed, Loading } from '../../ui'
import { withNumbers } from '../analyse/tree'
import { useKeys } from '../tactics/useKeys'
import { spot, type Result, type Round } from './api'
import { BACK, TITLE } from './words'

/** Between the moves of a solution that plays by itself (ms). */
const PACE = 800
/** The most time one answer can be said to have taken (seconds): longer, and they were somewhere else. */
const LONGEST = 300
const colour = (side: Side) => (side === 'white' ? 'White' : 'Black')

/** Moves that can be stepped through from the position, and how many of them are on the board. `glide`: the last one was
 * played just now, rather than stepped back to. */
interface Track { moves: string[]; at: number; playing: boolean; glide: boolean }
const STILL: Track = { moves: [], at: 0, playing: false, glide: false }

/** Where the board is when a result comes in. */
function opening({ tactic, played, solution }: Result): Track {
  if (!tactic) return { moves: played, at: Math.min(1, played.length), playing: played.length > 1, glide: true }
  // Their own move is on the board already if it's the solution's.
  return { moves: solution, at: played[0] === solution[0] ? 1 : 0, playing: true, glide: true }
}

export function Playing({ round, onRound, onDone }: {
  round: Round
  onRound: (round: Round) => void
  /** The last result has been read. */
  onDone: () => void
}) {
  // The result being read. The round has moved on to the next position by then.
  const [result, setResult] = useState<Result | null>(null)
  const [track, setTrack] = useState<Track>(STILL)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const { position } = round
  const shown = result ?? position
  const said = result ? null : (position?.said ?? null)

  const since = useRef(Date.now())
  const gone = useRef(false)
  useEffect(() => {
    gone.current = false
    return () => void (gone.current = true)
  }, [])
  const send = (ask: (seconds: number) => Promise<Round>) => {
    const seconds = Math.min(LONGEST, Math.max(0, (Date.now() - since.current) / 1000))
    setBusy(true)
    setFailed(null)
    ask(seconds).then(
      (next) => {
        if (gone.current) return
        since.current = Date.now()
        setBusy(false)
        setResult(next.result)
        setTrack(next.result ? opening(next.result) : STILL)
        onRound(next)
      },
      (e: Error) => {
        if (gone.current) return
        setBusy(false)
        setFailed({ error: e.message, retry: () => send(ask) })
      },
    )
  }
  const deciding = !result && !busy && position !== null && position.said === null
  const say = (something: boolean) => {
    if (deciding) send((seconds) => spot.say(round.id, position.number, something, seconds))
  }
  const play = (uci: string) => {
    if (result || busy || !position || position.said === null) return
    setTrack({ moves: [uci], at: 1, playing: false, glide: true })
    send((seconds) => spot.play(round.id, position.number, uci, seconds))
  }
  const next = () => {
    setTrack(STILL)
    setResult(null)
    if (round.done) onDone()
  }

  // The solution, or the answer to a move that wasn't sound, plays by itself until they step in.
  useEffect(() => {
    if (!track.playing) return
    const timer = setTimeout(
      () => setTrack((t) => (t.playing ? { ...t, at: t.at + 1, playing: t.at + 1 < t.moves.length, glide: true } : t)), PACE,
    )
    return () => clearTimeout(timer)
  }, [track])
  const step = (at: number) =>
    setTrack((t) => (result ? { ...t, at: Math.max(0, Math.min(t.moves.length, at)), playing: false, glide: at === t.at + 1 } : t))
  const show = (moves: string[], at = moves.length) => setTrack({ moves, at, playing: false, glide: false })

  useKeys(result !== null, next, { others: deciding ? { s: () => say(true), n: () => say(false) } : {} })
  useMoveKeys({ back: () => step(track.at - 1), forward: () => step(track.at + 1), first: () => step(0), last: () => step(track.moves.length) })

  const fen = shown?.fen
  const game = useMemo(() => gameFrom(track.moves.slice(0, track.at), fen), [fen, track])
  if (!shown) return null
  const last = track.at > 0 ? squaresOf(track.moves[track.at - 1]) : null
  return (
    <BoardStage
      title={TITLE} back={BACK} taken={false} flipKey={`spot ${round.id} ${shown.number}`}
      meta={<span>{shown.number} of {round.of}</span>}
      board={{
        game, orientation: shown.side, userColor: shown.side === 'white' ? 'w' : 'b',
        interactive: said !== null && !busy && track.at === 0, lastMove: last, badge: null, arrows: [], onMove: play,
        // A new position is just there: nothing moves until somebody plays something.
        animate: track.glide,
      }}
      under={<StepButtons at={track.at} of={track.moves.length} onStep={step} />}
    >
      <div className="tactics-panel">
        <Marks marks={round.marks} of={round.of} />
        <div className="tactics-task">
          <span className={`tactics-side ${shown.side}`} aria-hidden />
          <div>
            <strong>
              {result ? (result.right ? 'Right' : 'Not this time') : said === null ? TITLE : said ? 'Find the first move' : 'Play a sound move'}
            </strong>
            <span className="muted">{result ? `${colour(shown.side)} was to play` : `${colour(shown.side)} to play`}</span>
          </div>
        </div>
        {!result && said === null && (
          <div className="spot-answers" role="group" aria-label={TITLE}>
            <Button size="large" title="There’s something (S)" onClick={() => say(true)} disabled={!deciding}>There’s something</Button>
            <Button size="large" title="Nothing special (N)" onClick={() => say(false)} disabled={!deciding}>Nothing special</Button>
          </div>
        )}
        <div className="tactics-say" aria-live="polite">
          {failed ? (
            <Failed error={failed.error} onRetry={failed.retry} />
          ) : result ? (
            <Story result={result} track={track} onShow={show} />
          ) : busy && track.at > 0 ? (
            <Loading what="Checking your move…" />
          ) : said === true ? (
            <Callout tone="good" title="You’re right, there’s something">Play the move that starts it.</Callout>
          ) : said === false ? (
            <Callout tone="good" title="Right, there’s nothing special">Now play any move that gives nothing away.</Callout>
          ) : null}
        </div>
        {result && (
          <div className="tactics-buttons after">
            <Button variant="primary" size="large" icon="forward" onClick={next}>{round.done ? 'See how you did' : 'Next position'}</Button>
          </div>
        )}
      </div>
    </BoardStage>
  )
}

function Marks({ marks, of }: { marks: boolean[]; of: number }) {
  return (
    <div className="tactics-dots" role="img" aria-label={`${marks.filter(Boolean).length} right, ${marks.filter((m) => !m).length} wrong, ${of - marks.length} to go`}>
      {Array.from({ length: of }, (_, i) => <i key={i} className={marks[i] === undefined ? '' : marks[i] ? 'good' : 'bad'} />)}
    </div>
  )
}

/** How it went, and what there is to look at. */
function Story({ result, track, onShow }: { result: Result; track: Track; onShow: (moves: string[], at?: number) => void }) {
  const { tactic, right, title, text, played, solution, lines, game, fen, side, san } = result
  return (
    <>
      <Callout tone={right ? 'good' : 'bad'} title={title}>
        {text.map((line) => <p key={line}>{line}</p>)}
      </Callout>
      {tactic && <Moves fen={fen} moves={solution} track={track} onShow={onShow} />}
      {lines.length > 0 && (
        <div>
          <p className="muted">The engine’s best moves</p>
          <ol className="analyse-lines spot-lines">
            {lines.map((line) => (
              <li key={line.uci}>
                <div className="analyse-line">
                  <b className={line.eval.white_win >= 50 ? 'white' : 'black'}>{formatEval(line.eval)}</b>
                  <span>
                    {withNumbers(line.pv, startOf(fen)).map((label, i) => (
                      <button
                        key={i} type="button" title="Show the board after this move" onClick={() => onShow(line.moves, i + 1)}
                        className={track.moves === line.moves && track.at === i + 1 ? 'current' : ''}
                      >
                        {label}
                      </button>
                    ))}
                  </span>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
      {game && <p className="muted">{game.text}</p>}
      <div className="tactics-more">
        {/* The solution is on the board after a wrong move, or their own move, so each is a way back to the other. */}
        {played.length > 0 && !(tactic && right && played[0] === solution[0]) && (
          <Button size="small" icon="eye" onClick={() => onShow(played)}>{played.length > 1 ? `What answers ${san}` : `Your move, ${san}`}</Button>
        )}
        {game && <Button size="small" icon="eye" onClick={() => onShow(game.moves)}>The real game</Button>}
        <Button size="small" icon="search" to={analyseAddress({ fen, moves: track.moves, at: track.at, side })}>Analyse this</Button>
      </div>
    </>
  )
}

function Moves({ fen, moves, track, onShow }: { fen: string; moves: string[]; track: Track; onShow: (moves: string[], at?: number) => void }) {
  const labels = useMemo(
    () => withNumbers(gameFrom(moves, fen).history(), startOf(fen)), [fen, moves],
  )
  return (
    <div className="tactics-line" role="group" aria-label="The solution">
      {labels.map((label, i) => (
        <button
          key={i} type="button" className={`move ${track.moves === moves && track.at === i + 1 ? 'current' : ''}`}
          onClick={() => onShow(moves, i + 1)} aria-label={`Show the board after ${label}`}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
