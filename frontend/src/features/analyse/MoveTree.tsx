import { memo, useEffect, useMemo, useRef } from 'react'
import { Button } from '../../ui'
import {
  cut, hasOthers, labelOf, promote, rejoin, remove, rowsOf, turnings, type Cell, type Row, type Tree,
} from './tree'

const DEEPEST = 6 // steps in from the edge; past that the moves would have no room, and the brackets say the rest

/** Every move on the board: the main line in two columns, and each variation under the move it's instead of, further
 * in the deeper it is. The move on the board is kept in view without scrolling anything else. */
export function MoveTree({ tree, onGo }: {
  tree: Tree
  /** Has to stay the same from one step to the next, so that only the rows that change are drawn again. */
  onGo: (id: number) => void
}) {
  const list = useRef<HTMLOListElement>(null)
  const rows = useMemo(() => rowsOf(tree), [tree.moves, tree.fen])
  useEffect(() => {
    const box = list.current
    if (!box) return
    const move = box.querySelector('[aria-current]')
    if (!move) {
      box.scrollTo({ top: 0 })
      return
    }
    const top = move.getBoundingClientRect().top - box.getBoundingClientRect().top
    if (top < 30 || top > box.clientHeight - 60) box.scrollTo({ top: box.scrollTop + top - box.clientHeight / 2 })
  }, [tree])
  return (
    <ol className="analyse-tree" ref={list} aria-label="Moves">
      {rows.map((row) => <TreeRow key={row.key} row={row} current={holds(row, tree.at) ? tree.at : null} onGo={onGo} />)}
    </ol>
  )
}

const holds = (row: Row, id: number) =>
  row.kind === 'pair' ? row.white?.id === id || row.black?.id === id : row.cells.some((cell) => cell.id === id)

const TreeRow = memo(function TreeRow({ row, current, onGo }: { row: Row; current: number | null; onGo: (id: number) => void }) {
  const move = (cell: Cell) => (
    <button key={cell.id} type="button" aria-current={cell.id === current || undefined} onClick={() => onGo(cell.id)}>{cell.text}</button>
  )
  if (row.kind === 'aside') {
    return (
      <li className="analyse-variation" style={{ marginLeft: `${Math.min(row.level, DEEPEST) * 12}px` }}>
        {row.level > DEEPEST && <span className="muted" title={`${row.level} lines deep`}>{'›'.repeat(Math.min(row.level - DEEPEST, 3))}</span>}
        {row.cells.map(move)}
      </li>
    )
  }
  const side = (cell: Cell | null | undefined) => (cell ? move(cell) : <span className="muted">{cell === null && '…'}</span>)
  return (
    <li className="analyse-pair">
      <span className="muted">{row.number}.</span>
      {side(row.white)}
      {side(row.black)}
    </li>
  )
})

/** Where the moves part: each way on from here, the main one first. */
export function WaysOn({ tree, onGo }: { tree: Tree; onGo: (id: number) => void }) {
  const { next } = tree.moves[tree.at]
  if (next.length < 2) return null
  return (
    <div className="analyse-buttons analyse-ways" role="group" aria-label="The moves tried from here">
      <span>Next:</span>
      {next.map((id) => <Button key={id} size="small" onClick={() => onGo(id)}>{labelOf(tree, id)}</Button>)}
    </div>
  )
}

const BACK = 'Your browser’s Back button brings it back'

/** What can be done with the line the board is in. */
export function LineButtons({ tree, onGo, onChange }: {
  tree: Tree
  onGo: (to: (t: Tree) => Tree) => void
  /** A change to the moves themselves. */
  onChange: (change: (t: Tree) => Tree) => void
}) {
  const left = turnings(tree)
  const variation = left.at(-1)
  const ends = tree.at === 0 || tree.moves[tree.at].next.length === 0
  return (
    <div className="analyse-buttons">
      {variation !== undefined ? (
        <>
          <Button size="small" icon="back" onClick={() => onGo(rejoin)}>Back to the main line</Button>
          {left.length > 1 && (
            <Button size="small" variant="quiet" title="Put this line before the one it leaves" onClick={() => onChange(promote)}>Move it up</Button>
          )}
          <Button size="small" variant="quiet" onClick={() => onChange((t) => promote(t, true))}>Make this the main line</Button>
          <Button
            size="small" variant="quiet" icon="trash" title={`Takes away ${labelOf(tree, variation)} and all that follows it. ${BACK}`}
            onClick={() => onChange((t) => remove(t, variation))}
          >
            Delete this line
          </Button>
        </>
      ) : hasOthers(tree, tree.at) && (
        // On the main line that's the rest of the game, so it says from where.
        <Button
          size="small" variant="quiet" icon="trash" title={`The next line here becomes the main one. ${BACK}`}
          onClick={() => onChange((t) => remove(t, t.at))}
        >
          Delete this line from {labelOf(tree, tree.at)}
        </Button>
      )}
      {/* There but switched off at the end of a line, so what's below stays put from move to move. */}
      <Button size="small" variant="quiet" icon="trash" disabled={ends} title="Your browser’s Back button brings them back" onClick={() => onChange(cut)}>
        Delete the moves after this one
      </Button>
    </div>
  )
}
