import { useEffect, useMemo, useRef, useState } from 'react'
import { THREAT_ARROW } from '../../board/arrows'
import type { BoardProps, Mark } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, plyOffset, sans, squaresOf, startOf, type Side } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { MoveList } from '../../board/MoveList'
import { StepButtons } from '../../board/StepButtons'
import { Link, navigate } from '../../router'
import { Button, Callout, Chip, Failed, Loading, Page, ProgressBar, Tabs } from '../../ui'
import { Moment, recall, remember, useFetched, useKeys, useLook } from '../endgames/parts'
import { day } from '../games/api'
import { guess as api, type Answer, type Round, type Saved, type Verdict } from './api'
import { CHOOSE, addressOf, countOf, nameOf, players, resultOf, scheme, scoreOf } from './words'

const BACK = { to: CHOOSE, label: 'Guess the move' }
/** How long each move that plays itself waits (ms): quick through the opening, slow enough to follow after that. */
const OPENING = 330
const FOLLOW = 750
const DAY = 86400
const SIDES = [{ id: 'white', label: 'White' }, { id: 'black', label: 'Black' }] as const

const LOOKS: Record<Verdict, { tone: 'good' | 'info' | 'bad'; mark: Mark; dot: string; label: string }> = {
  same: { tone: 'good', mark: 'good', dot: 'full', label: 'the game’s move' },
  better: { tone: 'good', mark: 'good', dot: 'full', label: 'better than the game’s move' },
  equal: { tone: 'good', mark: 'good', dot: 'most', label: 'as good' },
  little: { tone: 'info', mark: 'info', dot: 'some', label: 'a little worse' },
  clear: { tone: 'bad', mark: 'bad', dot: 'none', label: 'clearly worse' },
}

/** One game, to guess `side`'s moves in. Without a side, they choose here. */
export function GuessGame({ id, side }: { id: string; side: Side | null }) {
  const { value: round, error, again } = useFetched(() => api.round(id))
  if (!round) {
    return <Page title="Guess the move" back={BACK}>{error ? <Failed error={error} onRetry={again} /> : <Loading />}</Page>
  }
  const chosen = side ?? round.game.color
  return <Going key={chosen} id={id} round={round} side={chosen} />
}

interface Guess { ply: number; uci: string; san: string; played: string; verdict: Verdict }

/** What's kept of a game half done, in case the page is reloaded. */
interface Kept {
  /** How many of the game's moves have been played on the board. */
  at: number
  /** The moves to guess, as they were when it was begun: going over the game can change what counts as book. */
  asked: number[]
  guesses: Guess[]
  /** A guess the engine is still comparing. It's kept as well: a guess can't be taken back. */
  pending: string | null
  /** The guess that's on the board, and how it compares. */
  shown: { uci: string; answer: Answer } | null
  /** Seconds spent on it so far. */
  spent: number
  over: { finished: boolean; sent: boolean; saved: Saved | null } | null
}

type Phase = 'ready' | 'yours' | 'checking' | 'answered' | 'playing' | 'over'

function phaseOf(run: Kept | null): Phase {
  if (!run) return 'ready'
  if (run.over) return 'over'
  if (run.pending) return 'checking'
  if (run.shown) return 'answered'
  return run.asked.includes(run.at) && !run.guesses.some((g) => g.ply === run.at) ? 'yours' : 'playing'
}

function Going({ id, round, side }: { id: string; round: Round; side: Side }) {
  const { fen, moves, points, handful, game } = round
  const key = `guess.${id}.${side}`
  const [run, setRun] = useState<Kept | null>(() => recall<Kept>(key))
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const [stopping, setStopping] = useState(false)
  /** Counts the times a comparison has been asked for again. */
  const [tries, setTries] = useState(0)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const phase = phaseOf(run)

  const latest = useRef(run)
  const change = (now: Kept | null) => {
    latest.current = now
    setRun(now)
    remember(key, now)
  }
  // Only the time the page is in view, up to the end.
  useEffect(() => {
    if (phase === 'ready' || phase === 'over') return
    let before = Date.now()
    const tick = setInterval(() => {
      const now = Date.now()
      // A longer gap than a tick's means the computer was asleep.
      if (!document.hidden && latest.current) {
        latest.current = { ...latest.current, spent: latest.current.spent + Math.max(0, Math.min(now - before, 2000)) / 1000 }
        remember(key, latest.current)
      }
      before = now
    }, 1000)
    return () => clearInterval(tick)
  }, [phase === 'ready' || phase === 'over'])
  /** Change some of the run as it is now. */
  const update = (some: Partial<Kept>) => latest.current && change({ ...latest.current, ...some })

  const at = run?.at ?? 0
  const guessed = run?.pending ?? run?.shown?.uci ?? null
  const onBoard = useMemo(() => [...moves.slice(0, at), ...(guessed ? [guessed] : [])], [at, guessed])
  const look = useLook(onBoard.length, phase)
  const shownMoves = useMemo(() => onBoard.slice(0, look.at), [onBoard, look.at])
  const position = useMemo(() => gameFrom(shownMoves, fen), [shownMoves])
  const plies = useMemo(() => sans(onBoard, fen).map((san, i) => ({ uci: onBoard[i], san, grade: null })), [onBoard])

  const start = () => {
    setFailed(null)
    setStopping(false)
    change({ at: 0, asked: round.asked[side], guesses: [], pending: null, shown: null, spent: 0, over: null })
  }

  const send = () => {
    const now = latest.current
    if (!now?.over || now.over.sent) return
    // Noted as it goes, so that a reload doesn't count it twice.
    const sent: Kept = { ...now, over: { ...now.over, sent: true } }
    change(sent)
    setFailed(null)
    /** Note what came of it, unless they've begun the game again meanwhile. */
    const note = (over: Partial<NonNullable<Kept['over']>>) => {
      const noted = { ...sent, over: { ...sent.over!, ...over } }
      if (alive.current && latest.current === sent) change(noted)
      else if (!alive.current && recall<Kept>(key)?.over) remember(key, noted)
      else return false
      return alive.current
    }
    api.result(id, {
      side, verdicts: now.guesses.map((g) => g.verdict), finished: now.over.finished, seconds: Math.min(DAY, now.spent),
    }).then(
      (saved) => void note({ saved }),
      (e: Error) => {
        if (note({ sent: false })) setFailed({ error: e.message, retry: send })
      },
    )
  }
  const finish = (finished: boolean) => {
    if (!latest.current || latest.current.over) return
    setStopping(false)
    setFailed(null)
    update({ pending: null, shown: null, over: { finished, sent: false, saved: null } })
    send()
  }
  // Reloaded after a result that didn't get through.
  useEffect(() => {
    if (phase === 'over' && run?.over && !run.over.sent) send()
  }, [])

  // The engine compares the guess with the game's move.
  useEffect(() => {
    const uci = run?.pending
    if (phase !== 'checking' || !uci) return
    let current = true
    api.attempt(id, at, uci).then(
      (answer) => {
        const now = latest.current
        if (!current || !now) return
        change({
          ...now, pending: null, shown: { uci, answer },
          guesses: [...now.guesses, { ply: at, uci, san: answer.guess, played: answer.played, verdict: answer.verdict }],
        })
      },
      (e: Error) => current && setFailed({
        error: e.message,
        retry: () => {
          setFailed(null)
          setTries((n) => n + 1)
        },
      }),
    )
    return () => {
      current = false
    }
  }, [phase, at, tries])

  const answer = run?.shown?.answer ?? null
  const first = run?.asked[0] ?? moves.length
  /** The game's own move, in place of the guess. If they're the same it's on the board already. */
  const goOn = () => {
    if (!answer) return
    update(answer.verdict === 'same' ? { shown: null, at: at + 1 } : { shown: null })
  }
  // The moves nobody guesses play themselves, and so does what follows the game's own move. Looking back holds them up,
  // and so does being asked whether to stop.
  const waits = !look.live || stopping
  useEffect(() => {
    if (waits || !(phase === 'playing' || (phase === 'answered' && answer?.verdict === 'same'))) return
    const timer = setTimeout(() => {
      if (phase === 'answered') goOn()
      else if (at < moves.length) update({ at: at + 1 })
      else finish(true)
    }, at < first ? OPENING : FOLLOW)
    return () => clearTimeout(timer)
  }, [phase, at, waits])

  const play = (uci: string) => {
    if (phase !== 'yours') return
    setFailed(null)
    update({ pending: uci })
  }

  const guesses = run?.guesses ?? []
  const score = guesses.reduce((sum, g) => sum + points[g.verdict], 0)
  const most = guesses.length * points.same
  const reading = phase === 'answered' && answer !== null && answer.verdict !== 'same'
  const nothing = round.asked[side].length === 0
  useKeys(
    phase === 'ready' ? (nothing ? null : start)
      : phase === 'over' ? () => navigate(CHOOSE)
        : !look.live ? () => look.step(onBoard.length)
          : reading ? goOn : null,
  )

  const lastMove = shownMoves[shownMoves.length - 1]
  const judged = look.live && answer && run?.shown ? run.shown.uci : null
  const reply = judged && answer?.reply ? squaresOf(answer.reply) : null
  const board: BoardProps = {
    game: position,
    orientation: side,
    userColor: side === 'white' ? 'w' : 'b',
    interactive: phase === 'yours' && look.live && !stopping,
    animate: look.live,
    lastMove: lastMove ? squaresOf(lastMove) : null,
    badge: null,
    arrows: reply ? [{ startSquare: reply.from, endSquare: reply.to, color: THREAT_ARROW }] : [],
    marks: judged && answer ? { [judged.slice(2, 4)]: LOOKS[answer.verdict].mark } : undefined,
    onMove: play,
  }

  const previous = guesses[guesses.length - 1]
  const status = () => {
    if (!look.live) return 'Looking back. Step forward to carry on.'
    if (phase === 'checking') return failed ? 'Your guess is still here.' : 'Comparing it with the game’s move…'
    if (phase === 'playing') return at < first ? 'Playing up to the first move to guess…' : 'The game goes on…'
    return `What did ${nameOf(side)} play here?`
  }
  const underWay = phase !== 'ready' && phase !== 'over'
  return (
    <BoardStage
      title="Guess the move" meta={[players(game), resultOf(game)].filter(Boolean).join(' · ')} back={BACK} board={board}
      flipKey={`guess ${id} ${side}`}
      under={<StepButtons at={look.at} of={onBoard.length} onStep={look.step} />}
      actions={underWay && (stopping ? (
        <span className="guess-stop" role="group" aria-label="Stop here?">
          <span>{guesses.length < handful ? 'Stop here? It’s too soon to keep a score.' : 'Stop here?'}</span>
          <Button size="small" variant="danger" onClick={() => finish(false)}>Stop</Button>
          <Button size="small" onClick={() => setStopping(false)}>Keep going</Button>
        </span>
      ) : (
        <Button size="small" variant="quiet" icon="flag" disabled={phase === 'checking' && !failed} onClick={() => setStopping(true)}>Stop here</Button>
      ))}
    >
      <div className="endgames-panel">
        {phase === 'ready' && <Ready id={id} round={round} side={side} onStart={start} />}

        {underWay && run && (
          <>
            <div className="endgames-goal">
              <Chip tone="accent">Guess {nameOf(side)}’s moves</Chip>
              <span className="muted">{guesses.length} of {run.asked.length} guessed</span>
            </div>
            <ProgressBar value={guesses.length / Math.max(1, run.asked.length)} label="Moves guessed" />
            <p className="guess-tally"><strong>{score}</strong> <span className="muted">{most ? `of ${most} points` : 'points'}</span></p>
            <Dots guesses={guesses} />
          </>
        )}

        {underWay && !(phase === 'answered' && look.live) && <p className="endgames-status" role="status">{status()}</p>}
        {phase === 'yours' && look.live && previous && (
          <p className="muted">
            {previous.verdict === 'same'
              ? `${previous.played} was the game’s move, and you guessed it.`
              : `You guessed ${previous.san}. The game’s move was ${previous.played}.`}
          </p>
        )}
        {phase === 'answered' && look.live && answer && (
          <>
            <Callout tone={LOOKS[answer.verdict].tone} title={answer.title}>
              {answer.text.map((text, i) => <p key={i}>{text}</p>)}
              <p className="muted">
                {answer.verdict !== 'same' && `You guessed ${answer.guess}, and the game went ${answer.played}. `}
                {countOf(answer.points, 'point')}.
              </p>
            </Callout>
            {reading && (
              <div className="endgames-buttons">
                <Button variant="primary" icon="forward" onClick={goOn}>Play the game’s move</Button>
              </div>
            )}
          </>
        )}
        {phase === 'over' && run?.over && <Over id={id} round={round} side={side} run={run} score={score} onAgain={start} />}
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}

        {onBoard.length > 0 && (
          <MoveList plies={plies} start={startOf(fen)} current={look.at - 1} onSelect={(index) => look.step(index + 1)} />
        )}
      </div>
    </BoardStage>
  )
}

/** The number the game gives the move at index `ply`. */
const numberOf = (ply: number, fen: string | null) => Math.floor((ply + plyOffset(fen)) / 2) + 1

/** What it's about and what a guess is worth, before it begins. */
function Ready({ id, round, side, onStart }: { id: string; round: Round; side: Side; onStart: () => void }) {
  const { game, asked, best, points, fen } = round
  const count = asked[side].length
  const first = Math.min(...asked[side])
  return (
    <>
      <p className="muted">
        {[day(game.played_at), game.set_position ? 'From a set position' : game.opening].filter(Boolean).join(' · ')}
      </p>
      <Tabs options={[...SIDES]} value={side} onChange={(to) => navigate(addressOf(id, to), { replace: true })} label="Whose moves to guess" />
      {count === 0 ? (
        <p>There’s nothing to guess for {nameOf(side)} here: every move was in the opening book, or the only one there was.</p>
      ) : (
        <>
          <p>
            Guess {nameOf(side)}’s moves, {count} in all.
            {first > 1 && !fen && ` The opening is played through first, and you guess from move ${numberOf(first, fen)} on.`}
            {' '}A move that was the only legal one isn’t asked for. Once you’ve made a guess it can’t be taken back.
          </p>
          <ul className="guess-scheme" aria-label="What a guess is worth">
            {scheme(points).map((s) => <li key={s.for}><strong>{s.points}</strong> {s.for}</li>)}
          </ul>
          {best[side] && <p>Your best is <strong>{scoreOf(best[side])}</strong>.</p>}
          <div className="endgames-buttons">
            <Button variant="primary" size="large" icon="start" onClick={onStart}>Start</Button>
          </div>
        </>
      )}
    </>
  )
}

/** How it went, and the guesses to look at again. */
function Over({ id, round: { points, moves, fen, asked, handful }, side, run, score, onAgain }: {
  id: string
  round: Round
  side: Side
  run: Kept
  score: number
  onAgain: () => void
}) {
  const { guesses, over } = run
  const count = (...which: Verdict[]) => guesses.filter((g) => which.includes(g.verdict)).length
  const n = guesses.length
  const worse = guesses.filter((g) => g.verdict === 'clear')
  const other: Side = side === 'white' ? 'black' : 'white'
  const saved = over?.saved
  return (
    <>
      <Moment
        icon="trophy" title={n > 0 ? `${score} of ${n * points.same}` : 'No guesses'}
        actions={
          <>
            <Button variant="primary" to={CHOOSE}>Another game</Button>
            <Button icon="refresh" onClick={onAgain}>Go through it again</Button>
            {asked[other].length > 0 && <Button variant="quiet" icon="flip" to={addressOf(id, other)}>Guess {nameOf(other)}’s moves</Button>}
            <Button variant="quiet" icon="book" to={`/analyse/games/${encodeURIComponent(id)}`}>See the game</Button>
          </>
        }
      >
        {n > 0 && (
          <p>
            {count('same')} of your {n === 1 ? '1 guess' : `${n} guesses`} matched the game.
            {' '}{count('same', 'better', 'equal')} {count('same', 'better', 'equal') === 1 ? 'was' : 'were'} as good as the game’s move or better.
          </p>
        )}
        {count('better') > 0 && <p>{count('better')} {count('better') === 1 ? 'was' : 'were'} better than what was played.</p>}
        {!over?.finished && <p className="muted">You stopped after {n} of {run.asked.length}.</p>}
        {saved && (
          <p className="muted">
            {!saved.recorded
              ? `A game that’s stopped before ${handful} guesses isn’t kept.`
              : !saved.before ? 'That’s your first score for this side of the game.'
                : saved.beaten ? `That’s a new best. It was ${scoreOf(saved.before)}.`
                  : saved.best && `Your best is still ${scoreOf(saved.best)}.`}
          </p>
        )}
      </Moment>
      <Dots guesses={guesses} />
      {worse.length > 0 && (
        <div className="guess-worse">
          <h3>Clearly worse than the game’s move</h3>
          <p className="muted">Each opens on the analysis board, before the move.</p>
          <ul>
            {worse.map((g) => (
              <li key={g.ply}>
                <Link to={analyseAddress({ moves, fen: fen ?? undefined, at: g.ply, side })}>
                  <span>You guessed <strong>{g.san}</strong></span>
                  <span className="muted">The game went {g.played}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}

/** A mark for each guess, fuller the better it was. */
function Dots({ guesses }: { guesses: Guess[] }) {
  return (
    <ol className="guess-dots" aria-label="Your guesses">
      {guesses.map((g) => (
        <li key={g.ply} className={LOOKS[g.verdict].dot} title={`${g.san}: ${LOOKS[g.verdict].label}`}>
          <span className="guess-hidden">{g.san}: {LOOKS[g.verdict].label}</span>
        </li>
      ))}
    </ol>
  )
}
