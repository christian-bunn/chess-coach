import { useEffect, useState, type ReactNode } from 'react'
import type { Eval } from '../api'
import { BackLink, Button } from '../ui'
import { isTyping } from '../ui/keys'
import { useTitle } from '../ui/title'
import { Board, type BoardProps } from './Board'
import { Captures } from './Captures'
import type { Clock } from './clock'
import { EvalBar } from './EvalBar'
import { GameClock } from './GameClock'
import { other, type Side } from './game'
import { captures } from './material'
import { setSoundsOn, soundsOn } from './sounds'

export interface StageProps {
  title: ReactNode
  /** Beside the title: who it's against, the opening. */
  meta?: ReactNode
  back?: { to: string; label: string }
  /** Buttons at the right of the title. */
  actions?: ReactNode
  /** What the board shows. It faces `orientation` until the student flips it. */
  board: BoardProps
  /** The bar beside the board. Leave it out where there's no evaluation; null keeps the place but says nothing yet. */
  evaluation?: Eval | null
  clock?: Clock | null
  /** A side's name, above and below the board (with its clock, in a timed game). */
  names?: (side: Side) => string
  toMove?: Side | null
  /** The pieces each side has taken. On by default. */
  taken?: boolean
  /** Under the board: a caption, a row of answers. */
  under?: ReactNode
  /** The panel beside the board. */
  children: ReactNode
}

/** Every page with a board: the board on one side, big, and a panel beside it (below it on a phone). */
export function BoardStage({
  title, meta, back, actions, board, evaluation, clock = null, names, toMove = null, taken = true, under, children,
}: StageProps) {
  useTitle(title)
  const [flipped, setFlipped] = useState(false)
  const [sounds, setSounds] = useState(soundsOn)
  // F turns the board round, as it does on the big chess sites.
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'f' || isTyping(e) || e.repeat) return
      e.preventDefault()
      setFlipped((f) => !f)
    }
    window.addEventListener('keydown', pressed)
    return () => window.removeEventListener('keydown', pressed)
  }, [])
  const facing: Side = flipped ? other(board.orientation) : board.orientation
  const material = taken ? captures(board.game) : null
  const edge = (side: Side) => (
    <div className="board-edge">
      {clock && <GameClock clock={clock} side={side} label={names?.(side) ?? ''} toMove={toMove === side} />}
      {material && <Captures pieces={side === 'white' ? material.byWhite : material.byBlack} by={side} edge={material.edge} />}
    </div>
  )
  return (
    <div className={`stage ${clock ? 'timed' : ''} ${evaluation === undefined ? 'no-eval' : ''} ${under ? 'has-under' : ''}`}>
      <header className="stage-head">
        <div className="stage-title">
          {back && <BackLink {...back} />}
          <h1>{title}</h1>
          {meta && <div className="stage-meta">{meta}</div>}
        </div>
        <div className="stage-tools">
          {actions}
          <Button
            variant="quiet" icon="flip" title="Flip the board (F)" aria-label="Flip the board" onClick={() => setFlipped((f) => !f)}
          />
          <Button
            variant="quiet" icon={sounds ? 'sound' : 'mute'} aria-pressed={sounds} aria-label="Board sounds"
            title={sounds ? 'Board sounds are on' : 'Board sounds are off'}
            onClick={() => {
              setSoundsOn(!sounds)
              setSounds(!sounds)
            }}
          />
        </div>
      </header>
      <div className="stage-body">
        <div className="stage-board">
          {evaluation !== undefined && <EvalBar evaluation={evaluation} orientation={facing} />}
          <div className="board-column">
            {edge(other(facing))}
            <Board {...board} orientation={facing} />
            {edge(facing)}
            {under}
          </div>
        </div>
        <aside className="stage-panel">{children}</aside>
      </div>
    </div>
  )
}
