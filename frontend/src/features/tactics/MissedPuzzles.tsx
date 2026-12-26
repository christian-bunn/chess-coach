import { useMemo } from 'react'
import { gameFrom, squaresOf } from '../../board/game'
import { Card } from '../../ui'
import type { TacticsPuzzle } from './api'
import { MiniBoard } from './MiniBoard'

/** The puzzles that got away, as little boards. Each opens to try again. */
export function MissedPuzzles({ puzzles }: { puzzles: TacticsPuzzle[] }) {
  return (
    <div className="tactics-missed">
      {puzzles.map((p) => <Missed key={p.id} puzzle={p} />)}
    </div>
  )
}

function Missed({ puzzle }: { puzzle: TacticsPuzzle }) {
  const fen = useMemo(() => gameFrom(puzzle.moves.slice(0, 1), puzzle.fen).fen(), [puzzle])
  const { from, to } = squaresOf(puzzle.moves[0])
  const side = puzzle.side === 'white' ? 'White' : 'Black'
  return (
    <Card to={again([puzzle])} className="tactics-missed-one" label={`Try again: ${side} to move, puzzle rating ${puzzle.rating}`}>
      <MiniBoard fen={fen} side={puzzle.side} mark={[from, to]} />
      <span><strong>{side} to move</strong> <span className="muted">rated {puzzle.rating}</span></span>
    </Card>
  )
}

/** The page that goes over these puzzles again. */
export const again = (puzzles: TacticsPuzzle[]) => `/tactics/set?ids=${puzzles.map((p) => p.id).join(',')}`
