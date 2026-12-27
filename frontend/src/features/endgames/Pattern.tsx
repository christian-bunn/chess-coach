import { useEffect, useMemo, useRef, useState } from 'react'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Failed, Loading, Page } from '../../ui'
import { endgames, type Hint, type PatternDetail, type Recorded, type Tried } from './api'
import { Line, Moment, comesBack, recall, remember, useFetched, useKeys, useLook } from './parts'

const BACK = { to: '/learn/mates', label: 'Checkmates' }
/** Between the moves of a line that plays itself (ms). */
const BEAT = 1000
const PAUSE = 500

/** How the exercises are going, kept in case the page is reloaded. */
interface Kept {
  began: number
  /** The positions that have been solved, from 0, and the ones that took more than one try or a hint. */
  solved: number[]
  missed: number[]
}

function recallRun(id: string): Kept | null {
  const kept = recall<Kept>(id)
  // Before, these were counts, which don't say which positions they were.
  return kept && Array.isArray(kept.solved) && Array.isArray(kept.missed) ? kept : null
}

/** The first position that's still to be solved, looking from `from` on and then from the start. */
function stillToSolve(pattern: PatternDetail, solved: number[], from = 0): number | null {
  const all = pattern.exercises.map((_, i) => (from + i) % pattern.exercises.length)
  return all.find((i) => !solved.includes(i)) ?? null
}

/** One checkmate pattern: how it looks first, then the student's turn. The address says how far along they are. */
export function PatternPage({ id }: { id: string }) {
  const { value: pattern, error, again } = useFetched(() => endgames.pattern(id))
  const asked = Number(useRoute().query.get('step') ?? 0)
  const [round, setRound] = useState(0) // doing it again may well start from the address it ended on
  if (!pattern) {
    return <Page title="Checkmates" back={BACK}>{error ? <Failed error={error} onRetry={again} /> : <Loading />}</Page>
  }
  const step = Number.isInteger(asked) && asked >= 0 && asked <= pattern.exercises.length ? asked : 0
  const doAgain = () => {
    remember(pattern.id, null)
    setRound((n) => n + 1)
    navigate(address(pattern, 1))
  }
  return step === 0
    ? <Look pattern={pattern} />
    : <Solve key={`${round} ${step}`} pattern={pattern} index={step - 1} onAgain={doAgain} />
}

const address = (pattern: PatternDetail, step: number) => `/learn/mates/${pattern.id}${step ? `?step=${step}` : ''}`

/** The example, playing itself through until the student steps through it themselves. */
function Look({ pattern }: { pattern: PatternDetail }) {
  const { fen, side, moves, note } = pattern.example
  const [shown, setShown] = useState(0)
  const [playing, setPlaying] = useState(true)
  useEffect(() => {
    if (!playing || shown >= moves.length) return
    const timer = setTimeout(() => setShown((n) => n + 1), shown === 0 ? BEAT * 1.4 : BEAT)
    return () => clearTimeout(timer)
  }, [shown, playing])
  const step = (to: number) => {
    setPlaying(false)
    setShown(Math.max(0, Math.min(moves.length, to)))
  }
  useMoveKeys({
    back: () => step(shown - 1),
    forward: () => step(shown + 1),
    first: () => step(0),
    last: () => step(moves.length),
  })
  const over = shown === moves.length
  const last = moves[shown - 1]
  // Looking at this again half way through the positions goes back to them, with what's been solved and missed so far.
  const [run] = useState(() => recallRun(pattern.id))
  const underWay = run !== null && run.solved.length + run.missed.length > 0
  const start = () => {
    if (!underWay) remember(pattern.id, null)
    navigate(address(pattern, underWay ? (stillToSolve(pattern, run.solved) ?? pattern.exercises.length - 1) + 1 : 1))
  }
  useKeys(start)
  return (
    <BoardStage
      title={pattern.name} back={BACK} taken={false}
      under={<StepButtons at={shown} of={moves.length} onStep={step} />}
      board={{
        game: useMemo(() => gameFrom(moves.slice(0, shown), fen), [shown]), orientation: side, interactive: false, userColor: 'w',
        lastMove: last ? squaresOf(last) : null, badge: null, arrows: [], onMove: () => {}, animate: playing && shown > 0,
      }}
    >
      <div className="endgames-panel">
        <h2>How to spot it</h2>
        <p>{pattern.spot}</p>
        <div className="endgames-buttons">
          <Button variant="primary" size="large" onClick={start}>{underWay ? 'Back to your turn' : 'Your turn'}</Button>
          <Button
            icon="refresh" disabled={playing && !over}
            onClick={() => {
              setShown(0)
              setPlaying(true)
            }}
          >
            Watch again
          </Button>
        </div>
        {over && <Callout tone="good" title="Checkmate"><p>{note}</p></Callout>}
      </div>
    </BoardStage>
  )
}

type Phase = 'yours' | 'thinking' | 'wrong' | 'solved' | 'finished'

/** One position to solve. The pattern is finished when they've all been solved. */
function Solve({ pattern, index, onAgain }: { pattern: PatternDetail; index: number; onAgain: () => void }) {
  const x = pattern.exercises[index]
  const [moves, setMoves] = useState<string[]>([])
  const [phase, setPhase] = useState<Phase>('yours')
  const [tried, setTried] = useState<Tried | null>(null)
  const [hint, setHint] = useState<{ found: Hint; steps: number } | null>(null)
  const [recorded, setRecorded] = useState<Recorded | null>(null)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const [kept, setKept] = useState<Kept>(() => recallRun(pattern.id) ?? { began: Date.now(), solved: [], missed: [] })
  /** Solved already, in this run: coming back to a position doesn't change how it went. */
  const solvedBefore = kept.solved.includes(index)
  const missed = kept.missed.includes(index) && !solvedBefore
  const miss = () => {
    if (solvedBefore || missed) return
    const now = { ...kept, missed: [...kept.missed, index] }
    setKept(now)
    remember(pattern.id, now)
  }
  /** The hint that's been asked for and isn't here yet. Once a move is made it's not wanted any more. */
  const asking = useRef<object | null>(null)
  const [waiting, setWaiting] = useState(false)
  const finishing = useRef(false)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const game = useMemo(() => gameFrom(moves, x.fen), [moves])
  const look = useLook(moves.length, phase)
  const shownGame = useMemo(() => (look.live ? game : gameFrom(moves.slice(0, look.at), x.fen)), [game, look.at])

  const play = async (uci: string) => {
    const before = moves
    asking.current = null
    setWaiting(false)
    setHint(null)
    setFailed(null)
    setPhase('thinking')
    setMoves([...before, uci])
    const asked = Date.now()
    try {
      const found = await endgames.tryMate(pattern.id, index, before, uci)
      if (found.reply) await new Promise((done) => setTimeout(done, Math.max(0, PAUSE - (Date.now() - asked))))
      if (!alive.current) return
      setTried(found)
      if (found.status === 'wrong') {
        miss()
        setPhase('wrong')
      } else if (found.status === 'solved') {
        const now = solvedBefore ? kept : { ...kept, solved: [...kept.solved, index] }
        setKept(now)
        remember(pattern.id, now)
        setPhase('solved')
      } else {
        setMoves([...before, uci, found.reply!.uci])
        setPhase('yours')
      }
    } catch (e) {
      if (!alive.current) return
      setMoves(before)
      setPhase('yours')
      setFailed({ error: (e as Error).message, retry: () => void play(uci) })
    }
  }

  const retry = () => {
    setMoves(moves.slice(0, -1))
    setTried(null)
    setPhase('yours')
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
    const wanted = () => {
      if (!alive.current || asking.current !== ask) return false
      asking.current = null
      setWaiting(false)
      return true
    }
    endgames.mateHint(pattern.id, index, moves).then(
      (found) => {
        if (!wanted()) return
        miss()
        setHint({ found, steps: 1 })
      },
      (e: Error) => wanted() && setFailed({ error: e.message, retry: askHint }),
    )
  }

  const finish = () => {
    if (finishing.current) return
    finishing.current = true
    setFailed(null)
    endgames.mateResult(pattern.id, kept.missed.length === 0, Math.min(86400, (Date.now() - kept.began) / 1000)).then(
      (r) => {
        remember(pattern.id, null)
        if (!alive.current) return
        setRecorded(r)
        setPhase('finished')
      },
      (e: Error) => {
        finishing.current = false
        if (alive.current) setFailed({ error: e.message, retry: finish })
      },
    )
  }
  // A reload or the Back button can land on a late position with the early ones not solved. Those come first: a run is
  // only finished, and only counts, when every position has been solved.
  const todo = stillToSolve(pattern, kept.solved, index + 1)
  const goOn = todo === null ? finish : () => navigate(address(pattern, todo + 1))
  const goOnLabel = todo === null ? 'Finish' : 'Next one'
  const next = recorded?.next && recorded.next.id !== pattern.id ? recorded.next : null
  const afterwards = pattern.tag ? `/tactics/theme/${pattern.tag}?count=8` : next ? `/learn/mates/${next.id}` : '/learn/mates'
  useKeys(
    phase === 'wrong' ? retry : phase === 'solved' ? goOn : phase === 'finished' ? () => navigate(afterwards) : null,
    phase === 'yours' ? askHint : null,
  )

  const last = moves[look.at - 1]
  const target = look.live ? last?.slice(2, 4) : undefined
  const board: BoardProps = {
    game: shownGame,
    orientation: x.side,
    userColor: x.side === 'white' ? 'w' : 'b',
    interactive: phase === 'yours' && look.live,
    animate: look.live,
    lastMove: last ? squaresOf(last) : null,
    badge: null,
    arrows: !look.live
      ? []
      : phase === 'wrong' && tried?.answer
        ? [{ startSquare: tried.answer.uci.slice(0, 2), endSquare: tried.answer.uci.slice(2, 4), color: THREAT_ARROW }]
        : hint?.steps === 2
          ? [{ startSquare: hint.found.uci.slice(0, 2), endSquare: hint.found.uci.slice(2, 4), color: BEST_ARROW }]
          : [],
    highlight: look.live && hint?.steps === 1 ? hint.found.uci.slice(0, 2) : null,
    marks: target && (phase === 'wrong' || phase === 'solved' || phase === 'finished') ? { [target]: phase === 'wrong' ? 'bad' : 'good' } : undefined,
    onMove: (uci) => void play(uci),
  }
  const left = x.mate_in - Math.floor(moves.length / 2)
  const side = x.side === 'white' ? 'White' : 'Black'

  const analyse = <Button variant="quiet" icon="search" to={analyseAddress({ fen: x.fen, moves, side: x.side })}>Analyse this</Button>

  return (
    <BoardStage
      title={pattern.name} back={BACK} board={board} taken={false} meta={<span>{index + 1} of {pattern.exercises.length}</span>}
      flipKey={`${pattern.id} ${index}`}
      under={<StepButtons at={look.at} of={moves.length} onStep={look.step} />}
    >
      <div className="endgames-panel">
        <div className="endgames-dots" aria-hidden>
          {pattern.exercises.map((_, i) => <i key={i} className={kept.solved.includes(i) ? 'done' : i === index ? 'now' : ''} />)}
        </div>
        {phase !== 'finished' && (
          <div>
            <h2>{x.goal === 'stop' ? 'Stop the mate' : left > 1 ? `Mate in ${left}` : 'Mate in one'}</h2>
            <p className="muted">
              {x.goal === 'stop'
                ? `You're ${side}, and mate is threatened. Find a move that stops it.`
                : `You're ${side}.${left > 1 ? ' Every move has to count.' : ''}`}
            </p>
          </div>
        )}
        {(phase === 'yours' || phase === 'thinking') && (
          <p className="endgames-status" role="status">
            {phase === 'thinking'
              ? 'Checking…'
              : !look.live
                ? 'Looking back. Step forward to carry on.'
                : hint
                  ? hint.steps === 1 ? `Try your ${hint.found.piece}.` : `${hint.found.san} is the move.`
                  : moves.length > 0 ? 'That\'s it. Keep going.' : missed ? 'Have another look.' : 'Your move.'}
          </p>
        )}
        {phase === 'wrong' && tried && (
          <>
            <Callout tone="bad" title="Not that one">
              <p>{wrongText(tried, x.goal, left, game.isStalemate())}</p>
            </Callout>
            <div className="endgames-buttons">
              <Button variant="primary" icon="back" onClick={retry}>Try again</Button>
            </div>
          </>
        )}
        {phase === 'solved' && tried && (
          <>
            <Callout tone="good" title={x.goal === 'stop' ? 'Stopped' : 'Checkmate'}><p>{tried.note}</p></Callout>
            <div className="endgames-buttons">
              <Button variant="primary" onClick={goOn}>{goOnLabel}</Button>
              {analyse}
            </div>
          </>
        )}
        {phase === 'finished' && recorded && (
          <Moment
            icon="crown" title={`${pattern.name.split(',')[0]}: done`}
            actions={
              <>
                <Button variant="primary" to={afterwards}>
                  {pattern.tag ? 'Find it in real games' : next ? `Next: ${next.title}` : 'All checkmates'}
                </Button>
                {pattern.tag && next && <Button to={`/learn/mates/${next.id}`}>Next: {next.title}</Button>}
                <Button icon="refresh" onClick={onAgain}>Do it again</Button>
                {analyse}
              </>
            }
          >
            <p>
              {kept.missed.length === 0
                ? 'Every one at the first try.'
                : `Solved, with ${kept.missed.length === 1 ? 'one' : kept.missed.length} that took another look.`}
            </p>
            <p className="muted">{comesBack(recorded.progress)}</p>
          </Moment>
        )}
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}
        {moves.length > 0 && <Line fen={x.fen} moves={moves} at={look.at} onStep={look.step} />}
        {phase === 'yours' && (
          <div className="endgames-buttons endgames-tools">
            <Button size="small" icon="bulb" onClick={askHint} disabled={waiting || hint?.steps === 2} title="Hint (H)">
              {hint ? 'Show the move' : 'Hint'}
            </Button>
            <Button size="small" variant="quiet" to={address(pattern, 0)}>How to spot it</Button>
            {solvedBefore && <Button size="small" onClick={goOn}>{goOnLabel}</Button>}
          </div>
        )}
      </div>
    </BoardStage>
  )
}

function wrongText(tried: Tried, goal: 'mate' | 'stop', left: number, stalemate: boolean): string {
  if (stalemate) return `${tried.san} is stalemate: they have no legal move and aren't in check, so it's a draw.`
  if (!tried.answer) return `${tried.san} doesn't do it.`
  if (goal === 'stop') return `After ${tried.san} they play ${tried.answer.san}.`
  if (left <= 1) return `${tried.san} isn't mate: they have ${tried.answer.san}.`
  return `After ${tried.san} they play ${tried.answer.san}, and it isn't mate in ${left} any more.`
}
