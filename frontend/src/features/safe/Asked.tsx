import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { Button, Callout } from '../../ui'
import { Line } from '../endgames/parts'
import type { Question, Truth } from './api'

/** The reply follows the move after this long (ms). */
const PAUSE = 800

/** A move on the board: as an arrow until it's been answered, and then played, with what comes of it. */
export function Asked({ question, truth, right, meta, back, top, way, children }: {
  question: Question
  /** What there is to say, once it's been answered. */
  truth: Truth | null
  /** Whether the answer was right. */
  right: boolean
  meta?: ReactNode
  back: { to: string; label: string }
  /** Above the question. */
  top?: ReactNode
  /** The button that goes on. */
  way?: ReactNode
  /** Under the question: the answers. */
  children?: ReactNode
}) {
  const line = truth?.line ?? []
  const [at, setAt] = useState(0)
  /** The move and the reply being shown by themselves. Stepping through them is quick and quiet. */
  const [playing, setPlaying] = useState(true)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => {
    if (!truth) return
    setAt(1)
    if (!truth.safe && truth.line.length > 1) timer.current = setTimeout(() => setAt(2), PAUSE)
    return () => clearTimeout(timer.current)
  }, [truth])
  const step = (to: number) => {
    clearTimeout(timer.current)
    setPlaying(false)
    setAt(Math.max(0, Math.min(line.length, to)))
  }
  useMoveKeys(line.length === 0 ? null : {
    back: () => step(at - 1),
    forward: () => step(at + 1),
    first: () => step(0),
    last: () => step(line.length),
  })

  const game = useMemo(() => gameFrom(line.slice(0, at), question.fen), [question, truth, at])
  const last = at > 0 ? line[at - 1] : question.before
  const arrow = (uci: string, color: string) => {
    const { from, to } = squaresOf(uci)
    return [{ startSquare: from, endSquare: to, color }]
  }
  const board: BoardProps = {
    game,
    orientation: question.color,
    userColor: question.color === 'white' ? 'w' : 'b',
    interactive: false,
    animate: playing,
    lastMove: last ? squaresOf(last) : null,
    badge: null,
    arrows: at === 0 ? arrow(question.uci, MOVE_ARROW) : truth && !truth.safe && at === 1 && line[1] ? arrow(line[1], THREAT_ARROW) : [],
    onMove: () => {},
  }
  return (
    <BoardStage
      title="Safe or not?" meta={meta} back={back} board={board} taken={false} flipKey={`safe ${question.id}`}
      under={<StepButtons at={at} of={line.length} onStep={step} />}
    >
      <div className="tactics-panel">
        {top}
        <div className="tactics-task">
          <span className={`tactics-side ${question.color}`} aria-hidden />
          <div>
            <strong>{truth ? `You played ${question.label}` : `You’re about to play ${question.label}`}</strong>
            <span className="muted">From your game against {question.opponent ?? 'an opponent'}, move {question.move}</span>
          </div>
        </div>
        {children}
        {truth && (
          <>
            <Callout tone={right ? 'good' : 'bad'} title={`${right ? 'Right' : 'No'}, ${truth.safe ? 'it’s safe' : 'it loses something'}`}>
              <p>{truth.text}</p>
            </Callout>
            {line.length > 1 && <Line fen={question.fen} moves={line} at={at} onStep={step} inGame />}
            <div className="tactics-more">
              <Button size="small" variant="quiet" icon="search" to={analyseAddress({ fen: question.fen, moves: line, at: 1, side: question.color })}>
                Analyse this
              </Button>
              {truth.game && (
                <Button size="small" variant="quiet" icon="book" to={`/analyse/games/${encodeURIComponent(truth.game)}?at=${truth.ply + 1}`}>
                  See the game
                </Button>
              )}
            </div>
          </>
        )}
        {way && <div className="tactics-buttons after">{way}</div>}
      </div>
    </BoardStage>
  )
}
