import { useEffect, useRef } from 'react'
import { GRADE_META } from '../board/grades'
import type { Ply } from '../board/game'
import { Icon, type IconName } from '../ui'

interface MovesProps {
  plies: Pick<Ply, 'san' | 'grade'>[]
  /** The move on the board (1 = White's first), or 0 for none. */
  current: number
  onSelect: (ply: number) => void
  /** The game starts with Black to move, at this move number (a set position). */
  start?: { move: number; black: boolean }
}

/** Every move of a game, with its grade. The move on the board is kept in view without scrolling anything else. */
export function Moves({ plies, current, onSelect, start = { move: 1, black: false } }: MovesProps) {
  const list = useRef<HTMLOListElement>(null)
  useEffect(() => {
    const box = list.current
    const move = box?.querySelector<HTMLElement>('[aria-current]')
    if (!box || !move) return
    const top = move.offsetTop - box.offsetTop
    if (top < box.scrollTop + 30 || top > box.scrollTop + box.clientHeight - 60) {
      box.scrollTo({ top: top - box.clientHeight / 2 })
    }
  }, [current, plies.length])

  const offset = start.black ? 1 : 0
  const rows = Math.ceil((plies.length + offset) / 2)
  const cell = (ply: number) => {
    const played = plies[ply - 1]
    if (!played) return ply < 1 ? <span className="muted">…</span> : <span />
    const meta = played.grade ? GRADE_META[played.grade.classification] : null
    return (
      <button
        type="button" aria-current={ply === current || undefined} onClick={() => onSelect(ply)}
        title={meta ? meta.label : 'Show this position'}
      >
        {meta && <span className="badge small" style={{ background: meta.color }}>{meta.symbol}</span>}
        {played.san}
      </button>
    )
  }
  return (
    <ol className="rev-moves" ref={list} aria-label="Moves">
      {Array.from({ length: rows }, (_, i) => (
        <li key={i}>
          <span className="muted">{start.move + i}.</span>
          {cell(i * 2 + 1 - offset)}
          {cell(i * 2 + 2 - offset)}
        </li>
      ))}
    </ol>
  )
}

/** Step through a game. Under the board, so it's there on a phone without scrolling. */
export function StepButtons({ at, of, onStep }: { at: number; of: number; onStep: (ply: number) => void }) {
  return (
    <div className="rev-steps" role="group" aria-label="Step through the game">
      <StepButton icon="first" label="Start" onClick={() => onStep(0)} disabled={at === 0} />
      <StepButton icon="left" label="Previous move (←)" onClick={() => onStep(at - 1)} disabled={at === 0} />
      <StepButton icon="right" label="Next move (→)" onClick={() => onStep(at + 1)} disabled={at >= of} />
      <StepButton icon="last" label="Last move" onClick={() => onStep(of)} disabled={at >= of} />
    </div>
  )
}

function StepButton({ icon, label, onClick, disabled }: { icon: IconName; label: string; onClick: () => void; disabled: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} title={label} aria-label={label}>
      <Icon name={icon} />
    </button>
  )
}
