import { Chess, DEFAULT_POSITION, SQUARES, type Square } from 'chess.js'
import { useState } from 'react'
import { position, type Line } from './line'

/** Square -> piece, as "wK". */
type Pieces = Partial<Record<Square, string>>

const FILES = 'abcdefgh'

function piecesOf(fen: string): Pieces {
  const game = new Chess(fen, { skipValidation: true })
  const found: Pieces = {}
  for (const square of SQUARES) {
    const piece = game.get(square)
    if (piece) found[square] = piece.color + piece.type.toUpperCase()
  }
  return found
}

function rows(pieces: Pieces): string {
  return [8, 7, 6, 5, 4, 3, 2, 1]
    .map((rank) =>
      [...FILES].map((file) => {
        const piece = pieces[`${file}${rank}` as Square]
        return piece ? (piece[0] === 'w' ? piece[1] : piece[1].toLowerCase()) : '1'
      }).join('').replace(/1+/g, (gap) => String(gap.length)),
    )
    .join('/')
}

/** Castling is possible for a king and rook that are still on their first squares. */
function rights(p: Pieces): string {
  const can = (king: Square, side: string, rook: Square) => p[king] === `${side}K` && p[rook] === `${side}R`
  return (
    (can('e1', 'w', 'h1') ? 'K' : '') + (can('e1', 'w', 'a1') ? 'Q' : '') + (can('e8', 'b', 'h8') ? 'k' : '') + (can('e8', 'b', 'a8') ? 'q' : '')
  )
}

/** Putting pieces on the board one at a time. */
export function useEditor() {
  const [pieces, setPieces] = useState<Pieces>({})
  const [chosen, choose] = useState<string | null>('wK')
  const [turn, setTurn] = useState<'w' | 'b'>('w')
  const [castling, setCastling] = useState(false)
  const fen = `${rows(pieces)} ${turn} ${(castling && rights(pieces)) || '-'} - 0 1`
  return {
    pieces, chosen, choose, turn, setTurn, castling, setCastling,
    /** The board as it stands, which needn't be a possible position yet. */
    game: () => new Chess(fen, { skipValidation: true }),
    /** Start from this position. */
    open: (from: string) => {
      setPieces(piecesOf(from))
      setTurn(from.split(' ')[1] === 'b' ? 'b' : 'w')
      setCastling(from.split(' ')[2] !== '-')
    },
    put: (square: string) =>
      setPieces((all) => {
        const next = { ...all }
        if (chosen === null || next[square as Square] === chosen) delete next[square as Square]
        else {
          // There's only one of each king, so putting one down picks it up from where it was.
          if (chosen[1] === 'K') for (const s of SQUARES) if (next[s] === chosen) delete next[s]
          next[square as Square] = chosen
        }
        return next
      }),
    start: () => {
      setPieces(piecesOf(DEFAULT_POSITION))
      setTurn('w')
      setCastling(true)
    },
    clear: () => setPieces({}),
    /** What to analyse. Throws an Error to show if it isn't a possible position. */
    line: (): Line => position(fen),
  }
}

export type Editor = ReturnType<typeof useEditor>
