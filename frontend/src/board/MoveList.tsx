import { useEffect, useRef } from 'react'
import { GRADE_META } from './grades'
import type { Ply } from './game'

interface MoveListProps {
  plies: Ply[]
  /** false during an unassisted game, so the grades don't give anything away. */
  showGrades?: boolean
  /** The move whose position is on the board (0-based); the last move unless an earlier one is being viewed. */
  current?: number
  /** Show the position after move `index` (clicking a move). */
  onSelect?: (index: number) => void
  /** The number the first move has, and whether it's Black's: for a game from a position that was set up. */
  start?: { move: number; black: boolean }
}

export function MoveList({ plies, showGrades = true, current = plies.length - 1, onSelect, start = { move: 1, black: false } }: MoveListProps) {
  const list = useRef<HTMLOListElement>(null)
  // The move on the board is kept in view: the newest as the game goes on, an earlier one while looking back.
  useEffect(() => {
    const box = list.current
    const move = box?.querySelector<HTMLElement>('.move.current')
    if (!box) return
    if (!move || current >= plies.length - 1) {
      box.scrollTo({ top: box.scrollHeight })
      return
    }
    const top = move.offsetTop - box.offsetTop
    if (top < box.scrollTop + 8 || top > box.scrollTop + box.clientHeight - 40) box.scrollTo({ top: top - box.clientHeight / 2 })
  }, [current, plies.length])

  if (plies.length === 0) return <p className="muted move-list-empty">No moves yet.</p>
  // With Black to move first, White's half of the first row is empty.
  const offset = start.black ? 1 : 0
  const cell = (index: number) => {
    const ply = plies[index]
    if (!ply) return index < 0 ? <span className="muted">…</span> : <span />
    return <MoveCell ply={ply} current={index === current} showGrade={showGrades} onSelect={onSelect && (() => onSelect(index))} />
  }
  return (
    <ol className="move-list" ref={list}>
      {Array.from({ length: Math.ceil((plies.length + offset) / 2) }, (_, i) => (
        <li key={i}>
          <span className="move-number">{start.move + i}.</span>
          {cell(i * 2 - offset)}
          {cell(i * 2 + 1 - offset)}
        </li>
      ))}
    </ol>
  )
}

function MoveCell({
  ply,
  current,
  showGrade,
  onSelect,
}: {
  ply: Ply
  current: boolean
  showGrade: boolean
  onSelect?: () => void
}) {
  const meta = ply.grade && showGrade ? GRADE_META[ply.grade.classification] : null
  return (
    <button
      type="button"
      className={`move ${current ? 'current' : ''}`}
      title={meta ? `${meta.label} · show this position` : 'Show this position'}
      onClick={onSelect}
      disabled={!onSelect}
    >
      {meta && (
        <span className="badge small" style={{ background: meta.color }}>
          {meta.symbol}
        </span>
      )}
      {ply.san}
    </button>
  )
}
