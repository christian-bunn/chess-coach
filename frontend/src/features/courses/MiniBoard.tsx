import { useMemo } from 'react'
import { gameFrom, type Side } from '../../board/game'
import { usePieces } from '../../board/pieces'
import { boardColours, usePrefs } from '../../prefs'

/** A small picture of the position after some moves, with the last one marked. */
export function MiniBoard({ moves, side }: { moves: string[]; side: Side }) {
  const colours = boardColours(usePrefs().board)
  const drawn = usePieces()
  const squares = useMemo(() => {
    const found = gameFrom(moves).board().flatMap((row, r) =>
      row.map((piece, f) => ({ piece, name: `${'abcdefgh'[f]}${8 - r}`, dark: (r + f) % 2 === 1 })))
    return side === 'black' ? found.reverse() : found
  }, [moves, side])
  const last = moves.at(-1) ?? ''
  return (
    <span className="courses-mini" aria-hidden>
      {squares.map(({ piece, name, dark }) => (
        <span
          key={name} style={{ backgroundColor: dark ? colours.dark : colours.light }}
          className={name === last.slice(0, 2) || name === last.slice(2, 4) ? 'moved' : ''}
        >
          {piece && drawn[`${piece.color}${piece.type.toUpperCase()}`]()}
        </span>
      ))}
    </span>
  )
}
