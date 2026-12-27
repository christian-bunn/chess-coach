import { useEffect, useMemo, useRef, useState } from 'react'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, moveLabel, sans, squaresOf, startOf } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { MoveList } from '../../board/MoveList'
import { StepButtons } from '../../board/StepButtons'
import { navigate } from '../../router'
import { fromNow } from '../../time'
import { Button, Callout, Chip, Failed, Loading, Page, ProgressBar } from '../../ui'
import type { Hint } from '../endgames/api'
import { Moment, recall, remember, useKeys, useLook } from '../endgames/parts'
import { finish, type Against, type Drill, type DrillDetail, type Verdict } from './api'
import { LIST, addressOf, cameFrom, goalText } from './words'

const BACK = { to: LIST, label: 'Finish it off' }
/** The opponent takes at least this long (ms), so its move is seen to follow yours. */
const PAUSE = 600

export function DrillPage({ id }: { id: string }) {
  const [drill, setDrill] = useState<DrillDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [asked, setAsked] = useState(0)
  useEffect(() => {
    let current = true
    finish.drill(id).then((found) => current && setDrill(found), (e: Error) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [asked])
  if (drill) return <Try drill={drill} />
  return (
    <Page title="Finish it off" back={BACK}>
      {error ? (
        <Failed
          error={error}
          onRetry={() => {
            setError(null)
            setAsked((n) => n + 1)
          }}
        />
      ) : <Loading />}
    </Page>
  )
}

/** What's kept of a try in case the page is reloaded. */
interface Kept {
  moves: string[]
  /** Moves taken back, whether they were caught or the student changed their mind. */
  slips: number
  hints: number
  began: number
  /** Who it's being played against: the one that suits the student can change from day to day. */
  against: Against
  /** The result has been sent (a try is recorded once). */
  recorded: boolean
}

/** `over`: it has failed, by a draw, checkmate or running out of moves. */
type Phase = 'ready' | 'yours' | 'thinking' | 'slipped' | 'over' | 'reached'

const FAILED = { drawn: 'A draw', lost: 'Checkmated', out_of_moves: 'Out of moves' } as const

function Try({ drill }: { drill: DrillDetail }) {
  const key = `finish.${drill.id}`
  const fresh = (): Kept => ({ moves: [], slips: 0, hints: 0, began: 0, against: drill.against, recorded: false })
  const [run, setRun] = useState<Kept>(() => recall<Kept>(key) ?? fresh())
  const [phase, setPhase] = useState<Phase>(run.moves.length ? 'yours' : 'ready')
  const [verdict, setVerdict] = useState<Verdict | null>(null)
  const [hint, setHint] = useState<{ found: Hint; steps: number } | null>(null)
  /** The better move has been asked for, after a slip. */
  const [better, setBetter] = useState(false)
  /** Just taken a move back. */
  const [back, setBack] = useState(false)
  const [recorded, setRecorded] = useState<Drill | null>(null)
  /** Another drill that's due, once this one is done. */
  const [next, setNext] = useState<Drill | null>(null)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  /** The hint that's been asked for and isn't here yet. Once the position changes it's not wanted any more. */
  const asking = useRef<object | null>(null)
  const [waiting, setWaiting] = useState(false)
  const dropHint = () => {
    asking.current = null
    setWaiting(false)
    setHint(null)
  }
  /** This try's result is on its way or in: it counts once. */
  const sent = useRef(run.recorded)

  const { moves, against } = run
  const game = useMemo(() => gameFrom(moves, drill.fen), [moves])
  const made = Math.ceil(moves.length / 2)
  const look = useLook(moves.length, phase)
  const shownGame = useMemo(() => (look.live ? game : gameFrom(moves.slice(0, look.at), drill.fen)), [game, look.at])
  const plies = useMemo(() => sans(moves, drill.fen).map((san, i) => ({ uci: moves[i], san, grade: null })), [moves])

  /** Change the try, and keep it for a reload as it was when it was last the student's turn. */
  const change = (now: Kept, turn = now.moves) => {
    setRun(now)
    remember(key, { ...now, moves: turn })
  }

  const record = (now: Kept, converted: boolean) => {
    if (sent.current) return
    sent.current = true
    send(now, converted)
  }
  const send = (now: Kept, converted: boolean) => {
    const clean = converted && now.slips === 0 && now.hints === 0
    const seconds = Math.max(0, Math.min(86400, (Date.now() - now.began) / 1000))
    setFailed(null)
    finish.result(drill.id, { converted, clean, seconds }).then(
      (after) => {
        if (!alive.current) return
        setRecorded(after)
        // Only a way on to the next one, so the page does without it if it can't be had.
        finish.list().then(({ drills }) => {
          if (alive.current) setNext(drills.find((d) => d.is_due && d.id !== drill.id) ?? null)
        }, () => {})
      },
      (e: Error) => alive.current && setFailed({ error: e.message, retry: () => send(now, converted) }),
    )
  }

  const play = async (uci: string) => {
    const before = run
    const began = before.began || Date.now()
    dropHint()
    setBetter(false)
    setBack(false)
    setFailed(null)
    setPhase('thinking')
    setRun({ ...before, began, moves: [...before.moves, uci] })
    const asked = Date.now()
    try {
      const { reply, verdict: found } = await finish.move(drill.id, before.moves, uci, against.id)
      if (reply) await new Promise((done) => setTimeout(done, Math.max(0, PAUSE - (Date.now() - asked))))
      if (!alive.current) return
      const now: Kept = { ...before, began, moves: [...before.moves, uci, ...(reply ? [reply.uci] : [])] }
      setVerdict(found)
      if (found.status === 'slipped') {
        change({ ...now, slips: now.slips + 1 }, before.moves)
        setPhase('slipped')
      } else if (found.status === 'reached' || found.status === 'drawn' || found.status === 'lost') {
        setRun(now)
        remember(key, null)
        setPhase(found.status === 'reached' ? 'reached' : 'over')
        record(now, found.status === 'reached')
      } else if (found.status === 'out_of_moves' && !now.recorded) {
        change({ ...now, recorded: true })
        setPhase('over')
        record(now, false)
      } else {
        change(now)
        setPhase('yours')
      }
    } catch (e) {
      if (!alive.current) return
      setRun(before)
      setPhase(before.moves.length ? 'yours' : 'ready')
      setFailed({ error: (e as Error).message, retry: () => void play(uci) })
    }
  }

  const takeBack = () => {
    // A slip has been counted already.
    change({ ...run, moves: moves.slice(0, moves.length % 2 ? -1 : -2), slips: run.slips + (phase === 'slipped' ? 0 : 1) })
    setVerdict(null)
    setFailed(null)
    setBetter(false)
    dropHint()
    setBack(true)
    setPhase('yours')
  }

  const again = () => {
    // A move or a hint that didn't get through belongs to the try being left. A result that didn't can still be sent.
    if (phase === 'yours') setFailed(null)
    remember(key, null)
    dropHint()
    // Leaving a try that went wrong counts as one.
    if (run.slips > 0 && phase !== 'reached') record(run, false)
    sent.current = false
    setRun(fresh())
    setVerdict(null)
    setBetter(false)
    setBack(false)
    setRecorded(null)
    setPhase('ready')
  }

  const askHint = () => {
    // A hint is about the position being played from.
    look.step(moves.length)
    if (hint) {
      setHint({ ...hint, steps: 2 })
      return
    }
    if (asking.current) return
    const ask = {}
    asking.current = ask
    setWaiting(true)
    setFailed(null)
    // Anything that changes the try drops the hint, so if it's still wanted, `run` is still how things are.
    const wanted = () => {
      if (!alive.current || asking.current !== ask) return false
      asking.current = null
      setWaiting(false)
      return true
    }
    finish.hint(drill.id, moves).then(
      (found) => {
        if (!wanted()) return
        change({ ...run, hints: run.hints + 1 })
        setHint({ found, steps: 1 })
      },
      (e: Error) => wanted() && setFailed({ error: e.message, retry: askHint }),
    )
  }

  const yours = phase === 'yours' || phase === 'ready'
  const last = moves[look.at - 1]
  const slippedAt = phase === 'slipped' ? moves[moves.length % 2 ? moves.length - 1 : moves.length - 2] : null
  const answer = phase === 'slipped' && verdict?.reply ? squaresFor(game, verdict.reply) : null
  // The better move belongs to the position before the slip.
  const kept = useMemo(
    () => (phase === 'slipped' && verdict?.better ? squaresFor(gameFrom(moves.slice(0, -1), drill.fen), verdict.better) : null),
    [phase, verdict, moves],
  )
  const showBetter = () => {
    setBetter(true)
    look.step(moves.length - 1)
  }
  const board: BoardProps = {
    game: shownGame,
    orientation: drill.color,
    userColor: drill.color === 'white' ? 'w' : 'b',
    interactive: yours && look.live,
    animate: look.live,
    lastMove: last ? squaresOf(last) : null,
    badge: null,
    arrows: !look.live
      ? better && kept && look.at === moves.length - 1 ? [{ startSquare: kept.from, endSquare: kept.to, color: BEST_ARROW }] : []
      : answer
        ? [{ startSquare: answer.from, endSquare: answer.to, color: THREAT_ARROW }]
        : hint?.steps === 2
          ? [{ startSquare: hint.found.uci.slice(0, 2), endSquare: hint.found.uci.slice(2, 4), color: BEST_ARROW }]
          : [],
    highlight: look.live && hint?.steps === 1 ? hint.found.uci.slice(0, 2) : null,
    marks: look.live && slippedAt ? { [slippedAt.slice(2, 4)]: 'bad' } : undefined,
    onMove: (uci) => void play(uci),
  }

  const clean = run.slips === 0 && run.hints === 0 && !run.recorded
  const spent = phase === 'over' && verdict?.status === 'out_of_moves'
  const goOn = () => navigate(next ? addressOf(next.id) : LIST)
  useKeys(
    phase === 'slipped' ? takeBack : phase === 'over' ? again : phase === 'reached' ? goOn : null,
    yours ? askHint : null,
  )

  const status = () => {
    if (phase === 'thinking') return `${against.name} is thinking…`
    if (!look.live) return 'Looking back. Step forward to carry on.'
    if (hint) return hint.steps === 1 ? `Try your ${hint.found.piece}.` : `${hint.found.san} is the engine's move.`
    if (back) return 'Take another look. The move you took back counts as help.'
    if (!verdict) return `${drill.color === 'white' ? 'White' : 'Black'} to move. It's your turn.`
    if (verdict.held > 0) return `An overwhelming lead, ${verdict.held} of ${drill.hold} moves held. Your move.`
    return `Still ahead, with winning chances of ${verdict.chance}%. Your move.`
  }
  const analyse = (
    <Button variant="quiet" icon="search" to={analyseAddress({ fen: drill.fen, moves, side: drill.color })}>Analyse this</Button>
  )
  const seeGame = drill.game && (
    <Button variant="quiet" icon="book" to={`/analyse/games/${drill.game}?at=${drill.ply}`}>See the game</Button>
  )
  // What was played in the game would give something away before it's over.
  const inTheGame = drill.played_san && `In the game, you began with ${moveLabel(0, drill.played_san, drill.fen)}.`

  return (
    <BoardStage
      title="Finish it off" meta={`against ${against.name} (about ${against.rating})`} back={BACK} board={board} taken={false}
      under={<StepButtons at={look.at} of={moves.length} onStep={look.step} />}
    >
      <div className="endgames-panel">
        <div className="endgames-goal">
          <Chip tone="accent">Win as {drill.color === 'white' ? 'White' : 'Black'}</Chip>
          <span className="muted">{Math.min(made, drill.budget)} of {drill.budget} moves</span>
        </div>
        <ProgressBar value={Math.min(1, made / drill.budget)} label="Moves used" />
        <p>{cameFrom(drill)}</p>
        {phase === 'ready' && (
          <p className="muted">
            {goalText(drill)} {against.name} plays the other side, and the engine checks every move you make.
          </p>
        )}

        {(phase === 'thinking' || yours) && <p className="endgames-status" role="status">{status()}</p>}

        {phase === 'slipped' && verdict && (
          <>
            <Callout tone="bad" title="The win slipped"><p>{verdict.message}</p></Callout>
            {better && kept && <p><strong>{verdict.better}</strong> is what the engine would play.</p>}
            <div className="endgames-buttons">
              <Button variant="primary" icon="back" onClick={takeBack}>Take it back</Button>
              {kept && !better && <Button icon="bulb" onClick={showBetter}>Show a better move</Button>}
              <Button onClick={again}>Start again</Button>
              {analyse}
            </div>
          </>
        )}
        {phase === 'over' && verdict && (
          <>
            <Callout tone={spent ? 'accent' : 'bad'} title={FAILED[verdict.status as keyof typeof FAILED]}>
              <p>{verdict.message}</p>
            </Callout>
            <p className="muted">That's a try that didn't win it.{comesBack(recorded)}</p>
            {inTheGame && <p className="muted">{inTheGame}</p>}
            <div className="endgames-buttons">
              <Button variant="primary" icon="refresh" onClick={again}>Try again</Button>
              {spent && <Button onClick={() => setPhase('yours')}>Play on</Button>}
              {analyse}
              {seeGame}
            </div>
          </>
        )}
        {phase === 'reached' && verdict && (
          <Moment
            icon={verdict.reason === 'mate' ? 'crown' : 'trophy'}
            title={verdict.reason === 'mate' ? 'Checkmate' : 'Won'}
            actions={
              <>
                <Button variant="primary" onClick={goOn}>{next ? 'The next one' : 'Back to the list'}</Button>
                <Button icon="refresh" onClick={again}>Play it again</Button>
                {analyse}
                {seeGame}
              </>
            }
          >
            <p>{verdict.message}</p>
            <p className="muted">
              {run.recorded
                ? 'It took more moves than you get, so have another go at it.'
                : clean ? 'All your own work, at the first try.' : 'You had some help on the way, so have another go without it.'}
              {comesBack(recorded)}
            </p>
            {inTheGame && <p className="muted">{inTheGame}</p>}
          </Moment>
        )}
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}

        {yours && (
          <div className="endgames-buttons endgames-tools">
            <Button size="small" icon="bulb" onClick={askHint} disabled={waiting || hint?.steps === 2} title="Hint (H)">
              {hint ? 'Show the move' : 'Hint'}
            </Button>
            {moves.length > 0 && <Button size="small" icon="back" onClick={takeBack}>Take back</Button>}
            {moves.length > 0 && <Button size="small" variant="quiet" onClick={again}>Start again</Button>}
          </div>
        )}

        {moves.length > 0 && (
          <MoveList plies={plies} start={startOf(drill.fen)} current={look.at - 1} onSelect={(index) => look.step(index + 1)} />
        )}
        {phase === 'ready' && <Remove id={drill.id} />}
      </div>
    </BoardStage>
  )
}

const comesBack = (after: Drill | null) => {
  if (!after) return ''
  return after.mastered && !after.is_due ? ` You've mastered it. It comes back ${fromNow(after.due)}, to be sure.` : ` It comes back ${fromNow(after.due)}.`
}

/** Removing a drill can't be undone, so it asks first. */
function Remove({ id }: { id: string }) {
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const remove = () => {
    setBusy(true)
    setError(null)
    finish.remove(id).then(
      () => {
        remember(`finish.${id}`, null)
        if (alive.current) navigate(LIST, { replace: true })
      },
      (e: Error) => {
        if (!alive.current) return
        setBusy(false)
        setError(e.message)
      },
    )
  }
  if (!sure) {
    return (
      <div className="finish-remove">
        <Button size="small" variant="quiet" icon="trash" onClick={() => setSure(true)}>Remove this position</Button>
      </div>
    )
  }
  return (
    <div className="finish-remove">
      <p role={error ? 'alert' : undefined}>
        {error ? `That didn't work. ${error}` : "Remove this position for good? It won't come back. The game itself stays."}
      </p>
      <div className="endgames-buttons">
        <Button size="small" variant="danger" disabled={busy} onClick={remove}>{error ? 'Try again' : 'Remove it'}</Button>
        <Button size="small" disabled={busy} onClick={() => setSure(false)}>Keep it</Button>
      </div>
    </div>
  )
}

/** The squares of a move given in SAN. */
function squaresFor(game: ReturnType<typeof gameFrom>, san: string): { from: string; to: string } | null {
  return game.moves({ verbose: true }).find((m) => m.san === san) ?? null
}
