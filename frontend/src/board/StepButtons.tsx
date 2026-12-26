import type { ReactNode } from 'react'
import { Icon, type IconName } from '../ui'

/** Step through a line of moves: `at` of its `of` moves are on the board. It goes under the board (BoardStage's
 * `under`), so it's there on a phone without scrolling. The arrow keys do the same: see useMoveKeys. */
export function StepButtons({ at, of, onStep, from = 0, label = 'Step through the moves', children }: {
  at: number
  of: number
  onStep: (ply: number) => void
  /** The earliest position that can be shown, where that isn't the start. */
  from?: number
  label?: string
  /** More buttons for the same row. */
  children?: ReactNode
}) {
  return (
    <div className="step-buttons" role="group" aria-label={label}>
      <StepButton icon="first" label="First position (↑)" onClick={() => onStep(from)} disabled={at <= from} />
      <StepButton icon="left" label="Previous move (←)" onClick={() => onStep(at - 1)} disabled={at <= from} />
      <StepButton icon="right" label="Next move (→)" onClick={() => onStep(at + 1)} disabled={at >= of} />
      <StepButton icon="last" label="Last position (↓)" onClick={() => onStep(of)} disabled={at >= of} />
      {children}
    </div>
  )
}

export function StepButton({ icon, label, onClick, disabled = false, pressed }: {
  icon: IconName
  label: string
  onClick: () => void
  disabled?: boolean
  pressed?: boolean
}) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} title={label} aria-label={label} aria-pressed={pressed}>
      <Icon name={icon} />
    </button>
  )
}
