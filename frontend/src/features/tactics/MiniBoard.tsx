import type { Side } from '../../board/game'
import { usePieces } from '../../board/pieces'
import { boardColours, usePrefs } from '../../prefs'

/** A small picture of a position, for lists. */
export function MiniBoard({ fen, side, mark = [] }: { fen: string; side: Side; mark?: string[] }) {
  const colours = boardColours(usePrefs().board)
  const drawn = usePieces()
  const rows = fen.split(' ')[0].split('/').map((row) => [...row].flatMap((c) => (/\d/.test(c) ? Array(Number(c)).fill('') : [c])))
  const squares = rows.flatMap((row, r) => row.map((piece: string, f) => ({ piece, name: `${'abcdefgh'[f]}${8 - r}`, dark: (r + f) % 2 === 1 })))
  if (side === 'black') squares.reverse()
  return (
    <div className="tactics-mini" aria-hidden>
      {squares.map(({ piece, name, dark }) => (
        <span key={name} style={{ backgroundColor: mark.includes(name) ? 'rgba(240, 186, 62, 0.75)' : dark ? colours.dark : colours.light }}>
          {piece && drawn[`${piece === piece.toUpperCase() ? 'w' : 'b'}${piece.toUpperCase()}`]()}
        </span>
      ))}
    </div>
  )
}
