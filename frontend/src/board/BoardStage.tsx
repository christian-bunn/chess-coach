import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { Eval } from '../api'
import { useRoute } from '../router'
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
  /** For a page that keeps which way the board faces itself (in its address, say): told the side to face when the
   * student flips it, and expected to pass that back as `board.orientation`. Without it the flip lasts as long as
   * the page does. */
  onFlip?: (facing: Side) => void
  /** What a flip belongs to, on a page that shows one thing after another (the next puzzle, a new game): each has
   * its own, and so starts the right way round. Without it, the flip belongs to the page's address. */
  flipKey?: string
  /** Nothing is on the board to look at yet (a list to choose from, a start button). On a phone the board makes way
   * for the panel then. (With something on the board, a page that has a way `back` takes the whole of a phone's
   * screen: the tabs along the bottom make way for it.) */
  idle?: boolean
  /** The panel beside the board. */
  children: ReactNode
}

// A flip is remembered with what it was made on, in this browser, so a reload, coming back to the page, or opening
// the app tomorrow finds the board the way it was left. Only the boards that are flipped are written down, and
// only the latest of them: the oldest drop off the list.
const FLIPS = 'chess-coach.flips'
const MOST_FLIPS = 60
function flips(): string[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(FLIPS) ?? '[]')
    return Array.isArray(kept) ? kept.filter((k): k is string => typeof k === 'string') : []
  } catch {
    return []
  }
}
const wasFlipped = (key: string): boolean => flips().includes(key)
function keepFlip(key: string, flipped: boolean) {
  try {
    const others = flips().filter((k) => k !== key)
    localStorage.setItem(FLIPS, JSON.stringify(flipped ? [...others, key].slice(-MOST_FLIPS) : others))
  } catch {
    // for this page only, then
  }
}

/** Every page with a board: the board on one side, big, and a panel beside it (below it on a phone). */
export function BoardStage({
  title, meta, back, actions, board, evaluation, clock = null, names, toMove = null, taken = true, under, onFlip, flipKey,
  idle = false, children,
}: StageProps) {
  useTitle(title)
  const { path } = useRoute()
  const flipOf = flipKey ?? path
  const [kept, setKept] = useState(() => ({ of: flipOf, flipped: wasFlipped(flipOf) }))
  // Something else is on the board now (the next puzzle, another game): its own flip, at once.
  const flip = kept.of === flipOf ? kept : { of: flipOf, flipped: wasFlipped(flipOf) }
  if (flip !== kept) setKept(flip)
  const flipped = flip.flipped
  const [sounds, setSounds] = useState(soundsOn)
  // F turns the board round, as it does on the big chess sites.
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'f' || isTyping(e) || e.repeat) return
      e.preventDefault()
      turn.current()
    }
    window.addEventListener('keydown', pressed)
    return () => window.removeEventListener('keydown', pressed)
  }, [])
  const facing: Side = !onFlip && flipped ? other(board.orientation) : board.orientation
  // The latest of each, for the key.
  const turn = useRef(() => {})
  turn.current = () => {
    if (onFlip) return onFlip(other(facing))
    keepFlip(flipOf, !flipped)
    setKept({ of: flipOf, flipped: !flipped })
  }
  const material = taken ? captures(board.game) : null
  const edge = (side: Side) => (
    <div className="board-edge">
      {clock && <GameClock clock={clock} side={side} label={names?.(side) ?? ''} toMove={toMove === side} />}
      {material && <Captures pieces={side === 'white' ? material.byWhite : material.byBlack} by={side} edge={material.edge} />}
    </div>
  )
  return (
    <div className={`stage ${clock ? 'timed' : ''} ${evaluation === undefined ? 'no-eval' : ''} ${under ? 'has-under' : ''} ${material ? 'has-taken' : ''} ${idle ? 'idle' : ''} ${back && !idle ? 'full' : ''}`}>
      <header className="stage-head">
        <div className="stage-title">
          {back && <BackLink {...back} />}
          <h1>{title}</h1>
          {meta && <div className="stage-meta">{meta}</div>}
        </div>
        <div className="stage-tools">
          {actions}
          <Button
            variant="quiet" icon="flip" title="Flip the board (F)" aria-label="Flip the board" onClick={() => turn.current()}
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
            {/* An idle board is hidden on a phone, and a hidden board can't glide a piece: it has no squares to
                measure, and the board's own code gives up with an error. So nothing glides while it's idle. */}
            <Board {...board} orientation={facing} animate={idle ? false : board.animate} />
            {edge(facing)}
            {under}
          </div>
        </div>
        <aside className="stage-panel">{children}</aside>
      </div>
    </div>
  )
}
