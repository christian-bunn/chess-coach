import { useEffect, useMemo, useRef, useState } from 'react'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, sans, squaresOf } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { StepButtons } from '../../board/StepButtons'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Chip, Failed, Loading, Page, ProgressBar } from '../../ui'
import { endgames, type DrillDetail, type DrillRecorded, type Hint, type Verdict } from './api'
import { Line, Moment, comesBack, countMoves, lineText, recall, remember, useKeys, useLook } from './parts'

const BACK = { to: '/learn/endgames', label: 'Endgames' }
/** The opponent takes at least this long (ms), so its move is seen to follow yours. */
const PAUSE = 600

/** Which starting position a drill was left half way through, so that opening it from a list goes back to that run. */
const underWay = (id: string) => `open.${id}`

/** One drill. The address keeps the starting position, so a reload brings the same one back. */
export function DrillPage({ id }: { id: string }) {
  const start = useRoute().query.get('start')
  const [drill, setDrill] = useState<DrillDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [asked, setAsked] = useState(0)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const open = (found: DrillDetail, replace: boolean) => {
    setDrill(found)
    navigate(`/learn/endgames/${id}?start=${encodeURIComponent(found.start.id)}`, { replace })
  }
  useEffect(() => {
    if (drill && drill.start.id === start) return
    let current = true
    setError(null)
    const left = start === null ? recall<string>(underWay(id)) : null
    const wanted = start ?? left
    endgames.drill(id, wanted === null ? {} : { start: wanted }).catch((e: Error) => {
      if (left === null) throw e
      // The position the run was left in may be gone from the drill. Any other will do.
      return endgames.drill(id, {})
    }).then(
      (found) => current && open(found, true),
      (e: Error) => current && setError(e.message),
    )
    return () => {
      current = false
    }
  }, [start, asked])

  if (!drill || error) {
    return (
      <Page title="Endgames" back={BACK}>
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
  const another = async () => {
    const found = await endgames.drill(id, { after: drill.start.id })
    // Somewhere else by now: don't bring them back.
    if (alive.current) open(found, false)
  }
  return <Run key={drill.start.id} drill={drill} onAnother={another} />
}

/** What's kept of a run in case the page is reloaded. */
interface Kept {
  moves: string[]
  /** Moves taken back, whether the coach stopped them or the student did. */
  slips: number
  hints: number
  began: number
  /** The mate the engine saw from the starting position, if it saw one. */
  mateIn?: number
  /** The result has been sent (a run is recorded once). */
  recorded: boolean
}

type Phase = 'ready' | 'yours' | 'thinking' | 'slipped' | 'spent' | 'reached'

const fresh = (): Kept => ({ moves: [], slips: 0, hints: 0, began: 0, recorded: false })

function Run({ drill, onAnother }: { drill: DrillDetail; onAnother: () => Promise<void> }) {
  const key = `${drill.id}.${drill.start.id}`
  const [run, setRun] = useState<Kept>(() => recall<Kept>(key) ?? fresh())
  const [phase, setPhase] = useState<Phase>(run.moves.length ? 'yours' : 'ready')
  const [verdict, setVerdict] = useState<Verdict | null>(null)
  const [hint, setHint] = useState<{ found: Hint; steps: number } | null>(null)
  /** The better move has been asked for, after a slip. */
  const [better, setBetter] = useState(false)
  /** Just taken a move back. */
  const [back, setBack] = useState(false)
  const [recorded, setRecorded] = useState<DrillRecorded | null>(null)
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
  /** This run's result is on its way or in: it counts once. */
  const sent = useRef(run.recorded)
  const leaving = useRef(false)

  const { moves } = run
  const game = useMemo(() => gameFrom(moves, drill.start.fen), [moves, drill.start.fen])
  const made = Math.ceil(moves.length / 2)
  const wins = drill.goal === 'win'
  const look = useLook(moves.length, phase)
  const shownGame = useMemo(() => (look.live ? game : gameFrom(moves.slice(0, look.at), drill.start.fen)), [game, look.at])

  /** Nothing to come back to: the run is over, or it's been given up. */
  const forget = () => {
    remember(key, null)
    remember(underWay(drill.id), null)
  }

  /** Change the run, and keep it for a reload as it was when it was last the student's turn. */
  const change = (next: Kept, turn = next.moves) => {
    setRun(next)
    remember(key, { ...next, moves: turn })
    remember(underWay(drill.id), drill.start.id)
  }

  const record = (now: Kept, passed: boolean) => {
    if (sent.current) return
    sent.current = true
    send(now, passed)
  }
  const send = (now: Kept, passed: boolean) => {
    const clean = passed && now.slips === 0 && now.hints === 0
    const seconds = Math.min(86400, (Date.now() - now.began) / 1000)
    setFailed(null)
    const took = Math.ceil(now.moves.length / 2) || undefined
    endgames.result(drill.id, drill.start.id, { passed, clean, seconds, moves: took }).then(
      (r) => alive.current && setRecorded(r),
      (e: Error) => alive.current && setFailed({ error: e.message, retry: () => send(now, passed) }),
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
      const { reply, verdict: found, mate_in } = await endgames.move(drill.id, drill.start.id, before.moves, uci)
      if (reply) await new Promise((done) => setTimeout(done, Math.max(0, PAUSE - (Date.now() - asked))))
      if (!alive.current) return
      const now: Kept = {
        ...before, began, mateIn: mate_in ?? before.mateIn, moves: [...before.moves, uci, ...(reply ? [reply.uci] : [])],
      }
      setVerdict(found)
      if (found.status === 'slipped') {
        change({ ...now, slips: now.slips + 1 }, before.moves)
        setPhase('slipped')
      } else if (found.status === 'reached') {
        setRun(now)
        forget()
        setPhase('reached')
        record(now, true)
      } else if (found.status === 'out_of_moves' && !now.recorded) {
        change({ ...now, recorded: true })
        setPhase('spent')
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

  /** Leaving a run that went wrong counts as a try. */
  const leave = () => {
    forget()
    dropHint()
    if (run.slips > 0 && phase !== 'reached') record(run, false)
  }
  const again = () => {
    // A move or a hint that didn't get through belongs to the run being left. A result that didn't can still be sent.
    if (phase === 'yours') setFailed(null)
    leave()
    sent.current = false
    setRun(fresh())
    setVerdict(null)
    setBetter(false)
    setBack(false)
    setRecorded(null)
    setPhase('ready')
  }
  const another = () => {
    if (leaving.current) return
    leaving.current = true
    leave()
    onAnother()
      .catch((e: Error) => alive.current && setFailed({ error: e.message, retry: another }))
      .finally(() => {
        leaving.current = false
      })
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
    // Anything that changes the run drops the hint, so if it's still wanted, `run` is still how things are.
    const wanted = () => {
      if (!alive.current || asking.current !== ask) return false
      asking.current = null
      setWaiting(false)
      return true
    }
    endgames.hint(drill.id, drill.start.id, moves).then(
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
  // The better move belongs to the position before the slip. The engine can name the very move that was played, when it
  // only sees what's wrong with it a move later; then there's nothing better to show.
  const kept = useMemo(() => {
    if (phase !== 'slipped' || !verdict?.better || sans(moves, drill.start.fen).at(-1) === verdict.better) return null
    return squaresFor(gameFrom(moves.slice(0, -1), drill.start.fen), verdict.better)
  }, [phase, verdict, moves])
  const showBetter = () => {
    setBetter(true)
    look.step(moves.length - 1)
  }
  const board: BoardProps = {
    game: shownGame,
    orientation: drill.side,
    userColor: drill.side === 'white' ? 'w' : 'b',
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

  const clean = run.slips === 0 && run.hints === 0
  const quick = phase === 'reached' && wins && pace(made, verdict?.reason === 'mate', run.mateIn, recorded)
  const next = recorded?.next && recorded.next.id !== drill.id ? recorded.next : null
  const goOn = next ? () => navigate(`/learn/endgames/${next.id}`) : another
  const done = clean && !run.recorded ? goOn : another
  const [begun, setBegun] = useState(false)
  const begin = () => setBegun(true)
  const intro = phase === 'ready' && !begun
  useKeys(
    intro ? begin : phase === 'slipped' ? takeBack : phase === 'spent' ? again : phase === 'reached' ? done : null,
    yours ? askHint : null,
  )

  const analyse = (
    <Button variant="quiet" icon="search" to={analyseAddress({ fen: drill.start.fen, moves, side: drill.side })}>Analyse this</Button>
  )

  return (
    <BoardStage
      title={drill.title} back={BACK} board={board} taken={false}
      under={<StepButtons at={look.at} of={moves.length} onStep={look.step} />}
    >
      <div className="endgames-panel">
        <div className="endgames-goal">
          <Chip tone={wins ? 'accent' : 'info'}>
            {wins ? 'Win' : 'Hold the draw'} as {drill.side === 'white' ? 'White' : 'Black'}
          </Chip>
          <span className="muted">
            {wins ? `${Math.min(made, drill.budget)} of ${drill.budget} moves` : `held ${Math.min(made, drill.budget)} of ${drill.budget}`}
          </span>
        </div>
        <ProgressBar value={made / drill.budget} label={wins ? 'Moves used' : 'Moves held'} tone={wins ? 'accent' : 'good'} />

        {intro && (
          <>
            <p>{drill.idea}</p>
            <Steps steps={drill.steps} />
            <p className="muted">{goalText(drill)} Start whenever you like, by making a move.</p>
            <div className="endgames-buttons">
              <Button variant="primary" size="large" onClick={begin}>Play it out</Button>
            </div>
          </>
        )}

        {(phase === 'thinking' || (yours && !intro)) && (
          <p className="endgames-status" role="status">
            {phase === 'thinking'
              ? 'They\'re thinking…'
              : !look.live
                ? 'Looking back. Step forward to carry on.'
                : hint
                  ? hint.steps === 1
                    ? `Try your ${hint.found.piece}.`
                    : `${hint.found.san} does it.`
                  : verdict?.status === 'on_track'
                    ? wins ? 'Still winning. Your move.' : 'Still a draw. Your move.'
                    : back
                      ? `Back to where it was still ${wins ? 'winning' : 'a draw'}. Look for another move.`
                      : 'Your move.'}
          </p>
        )}

        {phase === 'slipped' && verdict && (
          <>
            <Callout tone="bad" title={wins ? 'The win slipped' : 'The draw slipped'}>
              <p>{verdict.message}</p>
            </Callout>
            {better && (
              <p>
                <strong>{verdict.better}</strong> {wins ? 'keeps the win' : 'holds the draw'}.
                {verdict.line.length > 0 && ` After ${sans(moves, drill.start.fen).at(-1)} it could go ${lineText(drill.start.fen, moves.length, verdict.line)}.`}
              </p>
            )}
            <div className="endgames-buttons">
              <Button variant="primary" icon="back" onClick={takeBack}>Take it back</Button>
              {kept && !better && <Button icon="bulb" onClick={showBetter}>Show a better move</Button>}
              <Button onClick={again}>Start over</Button>
              {analyse}
            </div>
          </>
        )}
        {phase === 'spent' && verdict && (
          <>
            <Callout tone="accent" title="Out of moves"><p>{verdict.message}</p></Callout>
            <div className="endgames-buttons">
              <Button variant="primary" icon="refresh" onClick={again}>Try again</Button>
              <Button onClick={() => setPhase('yours')}>Finish it off</Button>
              {analyse}
            </div>
          </>
        )}
        {phase === 'reached' && verdict && (
          <Moment
            icon={verdict.reason === 'mate' ? 'crown' : wins ? 'trophy' : 'check'}
            title={verdict.reason === 'mate' ? 'Checkmate!' : wins ? 'Won!' : 'Draw held!'}
            actions={
              clean && !run.recorded ? (
                <>
                  {next && <Button variant="primary" onClick={goOn}>Next: {next.title}</Button>}
                  <Button variant={next ? 'plain' : 'primary'} onClick={another}>Another position</Button>
                  {analyse}
                </>
              ) : (
                <>
                  <Button variant="primary" icon="refresh" onClick={another}>Another position</Button>
                  {next && <Button onClick={goOn}>Next: {next.title}</Button>}
                  {analyse}
                </>
              )
            }
          >
            <p>{verdict.message}</p>
            {quick && <p>{quick}</p>}
            <p className="muted">
              {run.recorded
                ? 'It took more moves than the drill allows, so have another go at it.'
                : clean
                  ? 'All your own work, first time.'
                  : 'You had some help on the way. Try another position without it.'}
              {recorded && ` ${comesBack(recorded.progress)}`}
            </p>
          </Moment>
        )}
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}

        {yours && !intro && (
          <div className="endgames-buttons endgames-tools">
            <Button size="small" icon="bulb" onClick={askHint} disabled={waiting || hint?.steps === 2} title="Hint (H)">
              {hint ? 'Show the move' : 'Hint'}
            </Button>
            {moves.length > 0 && <Button size="small" icon="back" onClick={takeBack}>Take back</Button>}
            {moves.length > 0 && <Button size="small" variant="quiet" onClick={again}>Start over</Button>}
            <Button size="small" variant="quiet" onClick={another}>Another position</Button>
          </div>
        )}

        {moves.length > 0 && <Line fen={drill.start.fen} moves={moves} at={look.at} onStep={look.step} />}
        {!intro && phase !== 'reached' && <Steps steps={drill.steps} />}
      </div>
    </BoardStage>
  )
}

function goalText(drill: DrillDetail): string {
  if (drill.goal === 'draw') return `Hold out for ${drill.budget} moves, or reach a draw by the rules, and you've done it.`
  return drill.finish === 'mate'
    ? `Give checkmate within ${drill.budget} moves.`
    : `Get a pawn safely to the end, or take everything but their king, within ${drill.budget} moves.`
}

/** How quick a win was, beside the student's own best and what the engine saw. */
function pace(made: number, mate: boolean, mateIn: number | undefined, recorded: DrillRecorded | null): string {
  const best = recorded?.progress.best_moves
  return [
    // A checkmate's message has the count in it already.
    mate ? '' : `It took you ${countMoves(made)}.`,
    recorded?.quickest ? 'That\'s your quickest win in this drill so far.' : best ? `Your quickest win in this drill took ${countMoves(best)}.` : '',
    mate && mateIn ? `From the start, the engine saw mate in ${mateIn}.` : '',
  ].filter(Boolean).join(' ')
}

function Steps({ steps }: { steps: string[] }) {
  return (
    <ol className="endgames-steps">
      {steps.map((s) => <li key={s}>{s}</li>)}
    </ol>
  )
}

/** The squares of a move given in SAN. */
function squaresFor(game: ReturnType<typeof gameFrom>, san: string): { from: string; to: string } | null {
  return game.moves({ verbose: true }).find((m) => m.san === san) ?? null
}
