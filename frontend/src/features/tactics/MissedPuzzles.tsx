import { useMemo } from 'react'
import { gameFrom, squaresOf } from '../../board/game'
import { Card } from '../../ui'
import type { TacticsPuzzle } from './api'
import { MiniBoard } from './MiniBoard'

/** A page of puzzles that's open already: a link to it would go nowhere, so `go` starts it over. */
export interface Restart { to: string; go: () => void }

/** The puzzles that got away, as little boards. Each opens to try again. */
export function MissedPuzzles({ puzzles, restart }: { puzzles: TacticsPuzzle[]; restart?: Restart }) {
  return (
    <div className="tactics-missed">
      {puzzles.map((p) => <Missed key={p.id} puzzle={p} restart={restart} />)}
    </div>
  )
}

function Missed({ puzzle, restart }: { puzzle: TacticsPuzzle; restart?: Restart }) {
  const fen = useMemo(() => gameFrom(puzzle.moves.slice(0, 1), puzzle.fen).fen(), [puzzle])
  const { from, to } = squaresOf(puzzle.moves[0])
  const side = puzzle.side === 'white' ? 'White' : 'Black'
  return (
    <Card {...towards(again([puzzle]), restart)} className="tactics-missed-one" label={`Try again: ${side} to move, puzzle rating ${puzzle.rating}`}>
      <MiniBoard fen={fen} side={puzzle.side} mark={[from, to]} />
      <span><strong>{side} to move</strong> <span className="muted">rated {puzzle.rating}</span></span>
    </Card>
  )
}

/** The page that goes over these puzzles again. */
export const again = (puzzles: TacticsPuzzle[]) => setOf(puzzles.map((p) => p.id))
export const setOf = (ids: string[]) => `/tactics/set?ids=${ids.join(',')}`

/** What a button or card needs to get to a page: a link or, if it's the one that's open, a way to start it over. */
export const towards = (to: string, restart?: Restart): { to: string; onClick?: undefined } | { to?: undefined; onClick: () => void } =>
  (restart?.to === to ? { onClick: restart.go } : { to })
