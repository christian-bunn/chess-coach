import { useEffect, useMemo, useRef, useState } from 'react'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { navigate, useRoute } from '../../router'
import { Button, Callout, Failed, Loading, Page } from '../../ui'
import { endgames, type Hint, type PatternDetail, type Recorded, type Tried } from './api'
import { Moment, comesBack, recall, remember, useFetched, useKeys } from './parts'

const BACK = { to: '/learn/mates', label: 'Checkmates' }
/** Between the moves of a line that plays itself (ms). */
const BEAT = 1000
const PAUSE = 500

/** How the exercises are going, kept in case the page is reloaded. */
interface Kept {
  began: number
  solved: number
  missed: number
  /** The position that's been missed but not solved yet, from 0. */
  missing?: number
}

/** One checkmate pattern: how it looks first, then the student's turn. The address says how far along they are. */
export function PatternPage({ id }: { id: string }) {
  const { value: pattern, error, again } = useFetched(() => endgames.pattern(id))
  const asked = Number(useRoute().query.get('step') ?? 0)
  if (!pattern) {
    return <Page title="Checkmates" back={BACK}>{error ? <Failed error={error} onRetry={again} /> : <Loading />}</Page>
  }
  const step = Number.isInteger(asked) && asked >= 0 && asked <= pattern.exercises.length ? asked : 0
  return step === 0
    ? <Look pattern={pattern} />
    : <Solve key={step} pattern={pattern} index={step - 1} />
}

const address = (pattern: PatternDetail, step: number) => `/learn/mates/${pattern.id}${step ? `?step=${step}` : ''}`

/** The example, playing itself through. */
function Look({ pattern }: { pattern: PatternDetail }) {
  const { fen, side, moves, note } = pattern.example
  const [shown, setShown] = useState(0)
  useEffect(() => {
    if (shown >= moves.length) return
    const timer = setTimeout(() => setShown((n) => n + 1), shown === 0 ? BEAT * 1.4 : BEAT)
    return () => clearTimeout(timer)
  }, [shown])
  const over = shown === moves.length
  const last = moves[shown - 1]
  const start = () => {
    remember(pattern.id, null)
    navigate(address(pattern, 1))
  }
  useKeys(start)
  return (
    <BoardStage
      title={pattern.name} back={BACK} taken={false}
      board={{
        game: useMemo(() => gameFrom(moves.slice(0, shown), fen), [shown]), orientation: side, interactive: false, userColor: 'w',
        lastMove: last ? squaresOf(last) : null, badge: null, arrows: [], onMove: () => {}, animate: shown > 0,
      }}
    >
      <div className="endgames-panel">
        <h2>How to spot it</h2>
        <p>{pattern.spot}</p>
        <div className="endgames-buttons">
          <Button variant="primary" size="large" onClick={start}>Your turn</Button>
          <Button icon="refresh" onClick={() => setShown(0)} disabled={!over}>Watch again</Button>
        </div>
        {over && <Callout tone="good" title="Checkmate"><p>{note}</p></Callout>}
      </div>
    </BoardStage>
  )
}

type Phase = 'yours' | 'thinking' | 'wrong' | 'solved' | 'finished'

/** One position to solve. The last one finishes the pattern. */
function Solve({ pattern, index }: { pattern: PatternDetail; index: number }) {
  const x = pattern.exercises[index]
  const [moves, setMoves] = useState<string[]>([])
  const [phase, setPhase] = useState<Phase>('yours')
  const [tried, setTried] = useState<Tried | null>(null)
  const [hint, setHint] = useState<{ found: Hint; steps: number } | null>(null)
  const [recorded, setRecorded] = useState<Recorded | null>(null)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  const [kept, setKept] = useState<Kept>(() => recall<Kept>(pattern.id) ?? { began: Date.now(), solved: 0, missed: 0 })
  const missed = kept.missing === index
  const miss = () => {
    const now = { ...kept, missing: index }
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
  const lastOne = index + 1 === pattern.exercises.length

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
        const now: Kept = { began: kept.began, solved: kept.solved + 1, missed: kept.missed + (missed ? 1 : 0) }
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
    // Positions skipped by going straight to an address weren't solved, so that isn't a clean run.
    const clean = kept.missed === 0 && kept.solved >= pattern.exercises.length
    endgames.mateResult(pattern.id, clean, Math.min(86400, (Date.now() - kept.began) / 1000)).then(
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
  const goOn = lastOne ? finish : () => navigate(address(pattern, index + 2))
  const next = recorded?.next && recorded.next.id !== pattern.id ? recorded.next : null
  const afterwards = pattern.tag ? `/tactics/theme/${pattern.tag}?count=8` : next ? `/learn/mates/${next.id}` : '/learn/mates'
  useKeys(
    phase === 'wrong' ? retry : phase === 'solved' ? goOn : phase === 'finished' ? () => navigate(afterwards) : null,
    phase === 'yours' ? askHint : null,
  )

  const last = moves.at(-1)
  const target = last?.slice(2, 4)
  const board: BoardProps = {
    game,
    orientation: x.side,
    userColor: x.side === 'white' ? 'w' : 'b',
    interactive: phase === 'yours',
    lastMove: last ? squaresOf(last) : null,
    badge: null,
    arrows: phase === 'wrong' && tried?.answer
      ? [{ startSquare: tried.answer.uci.slice(0, 2), endSquare: tried.answer.uci.slice(2, 4), color: THREAT_ARROW }]
      : hint?.steps === 2
        ? [{ startSquare: hint.found.uci.slice(0, 2), endSquare: hint.found.uci.slice(2, 4), color: BEST_ARROW }]
        : [],
    highlight: hint?.steps === 1 ? hint.found.uci.slice(0, 2) : null,
    marks: target && (phase === 'wrong' || phase === 'solved' || phase === 'finished') ? { [target]: phase === 'wrong' ? 'bad' : 'good' } : undefined,
    onMove: (uci) => void play(uci),
  }
  const left = x.mate_in - Math.floor(moves.length / 2)
  const side = x.side === 'white' ? 'White' : 'Black'

  return (
    <BoardStage title={pattern.name} back={BACK} board={board} taken={false} meta={<span>{index + 1} of {pattern.exercises.length}</span>}>
      <div className="endgames-panel">
        <div className="endgames-dots" aria-hidden>
          {pattern.exercises.map((_, i) => <i key={i} className={i < index || (i === index && (phase === 'solved' || phase === 'finished')) ? 'done' : i === index ? 'now' : ''} />)}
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
              <Button variant="primary" onClick={goOn}>{lastOne ? 'Finish' : 'Next one'}</Button>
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
              </>
            }
          >
            <p>
              {kept.missed === 0
                ? 'Every one at the first try.'
                : `Solved, with ${kept.missed === 1 ? 'one' : kept.missed} that took another look.`}
            </p>
            <p className="muted">{comesBack(recorded.progress)}</p>
          </Moment>
        )}
        {failed && <Failed error={failed.error} onRetry={failed.retry} />}
        {phase === 'yours' && (
          <div className="endgames-buttons endgames-tools">
            <Button size="small" icon="bulb" onClick={askHint} disabled={waiting || hint?.steps === 2} title="Hint (H)">
              {hint ? 'Show the move' : 'Hint'}
            </Button>
            <Button size="small" variant="quiet" to={address(pattern, 0)}>How to spot it</Button>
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
