import { Chess } from 'chess.js'
import { toMove } from './game'

const NAMES = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' } as const

export interface Worded {
  /** "Knight to f3" */
  words: string
  /** "Nf3" */
  san: string
  /** The piece that moves, as the piece sets name it: "wN". */
  piece: string
}

const capital = (text: string) => text[0].toUpperCase() + text.slice(1)

/** A move said the way it would be across a board, for someone who doesn't read notation yet: "Knight to f3",
 * "Bishop takes the knight on c6", "Castle on the king's side". Null if it can't be played in the position. */
export function inWords(fen: string, uci: string): Worded | null {
  let move
  try {
    move = new Chess(fen).move(toMove(uci))
  } catch {
    return null
  }
  const name = NAMES[move.piece]
  // Two of a kind could go there ("Nbd2"), so it says which one.
  const which = move.piece !== 'p' && move.san.replace(/[x+#]/g, '').length > 3 ? `${name} on ${move.from}` : name
  let words: string
  if (move.isKingsideCastle()) words = 'Castle on the king’s side'
  else if (move.isQueensideCastle()) words = 'Castle on the queen’s side'
  else if (move.isEnPassant()) words = `Pawn takes the pawn beside it, landing on ${move.to}`
  else if (move.captured) words = `${capital(which)} takes the ${NAMES[move.captured]} on ${move.to}`
  else words = `${capital(which)} to ${move.to}`
  if (move.promotion) words += `, becoming a ${NAMES[move.promotion]}`
  if (move.san.endsWith('#')) words += ', checkmate'
  else if (move.san.endsWith('+')) words += ', check'
  return { words, san: move.san, piece: `${move.color}${move.piece.toUpperCase()}` }
}
