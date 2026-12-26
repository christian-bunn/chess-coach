import { Chess, DEFAULT_POSITION, SQUARES, type Square } from 'chess.js'
import { useState } from 'react'
import { castlingOn, position } from './line'
import type { Tree } from './tree'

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

/** Putting pieces on the board one at a time. */
export function useEditor() {
  const [pieces, setPieces] = useState<Pieces>({})
  const [chosen, choose] = useState<string | null>('wK')
  const [turn, setTurn] = useState<'w' | 'b'>('w')
  const [wanted, setWanted] = useState('') // castling, as in a FEN: some of KQkq
  // The position it was opened with. Until a piece moves, who can take in passing and the 50-move count still hold.
  const [opened, setOpened] = useState(DEFAULT_POSITION)
  const [, , , passing, quiet, number] = opened.split(' ')
  const possible = castlingOn((square) => pieces[square])
  const castling = [...possible].filter((right) => wanted.includes(right)).join('')
  const untouched = opened.startsWith(`${rows(pieces)} ${turn} `)
  const fen = `${rows(pieces)} ${turn} ${castling || '-'} ${untouched ? `${passing} ${quiet}` : '- 0'} ${number}`
  return {
    pieces, chosen, choose, turn, setTurn, castling,
    /** The ways of castling the pieces allow. */
    possible,
    allowCastling: (right: string, allowed: boolean) => setWanted((all) => all.replace(right, '') + (allowed ? right : '')),
    /** The board as it stands, which needn't be a possible position yet. */
    game: () => new Chess(fen, { skipValidation: true }),
    /** Start from this position. */
    open: (from: string) => {
      setPieces(piecesOf(from))
      setTurn(from.split(' ')[1] === 'b' ? 'b' : 'w')
      setWanted(from.split(' ')[2])
      setOpened(from)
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
      setWanted('KQkq')
      setOpened(DEFAULT_POSITION)
    },
    clear: () => {
      setPieces({})
      setWanted('')
      setOpened(DEFAULT_POSITION)
    },
    /** What to analyse. Throws an Error to show if it isn't a possible position. */
    tree: (): Tree => position(fen),
  }
}

export type Editor = ReturnType<typeof useEditor>
