import { Chess } from 'chess.js'
import type { Eval, MoveGrade } from '../api'

export type Side = 'white' | 'black'

export interface Ply {
  uci: string
  san: string
  grade: MoveGrade | null
  /** The grade of a move that was on the board when the game began (one played on from an opening line), worked out
   * for its review. It's there to be shown: such a move isn't one of the game's own, and isn't counted as one. */
  given?: MoveGrade | null
}

/** The game as it stood when the review was opened. Practising moves in the review doesn't change it. */
export interface ReviewSnapshot {
  plies: Ply[]
  evals: (Eval | null)[]
  userColor: Side
  /** How the game ended, or null if it's still going. */
  result: string | null
  /** The position it began from, if that was set up (FEN). Left out, or null, for the normal start. */
  fen?: string | null
}

/** "e7e8q" as chess.js takes it. */
export function toMove(uci: string) {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }
}

/** Where a move went from and to, for highlighting it or drawing it. */
export const squaresOf = (uci: string) => ({ from: uci.slice(0, 2), to: uci.slice(2, 4) })

/** The game after `moves` (UCI), from the start or from `fen`. */
export function gameFrom(moves: string[], fen?: string | null): Chess {
  const game = new Chess(fen ?? undefined)
  for (const uci of moves) game.move(toMove(uci))
  return game
}

export function buildGame(plies: Ply[], fen?: string | null): Chess {
  return gameFrom(plies.map((p) => p.uci), fen)
}

/** How far into a game a position is by its own numbering, in moves by either side: 0 for the normal start, 45 for one
 * with Black to play at move 23. A game's move at index `i` is number `i + plyOffset(fen)` of these. */
export function plyOffset(fen?: string | null): number {
  if (!fen) return 0
  const [, turn, , , , move] = fen.split(' ')
  return (Math.max(1, Number(move) || 1) - 1) * 2 + (turn === 'b' ? 1 : 0)
}

/** Whose move the one at 0-based `index` is, in a game from `fen`. */
export const sideAt = (index: number, fen?: string | null): Side => ((index + plyOffset(fen)) % 2 === 0 ? 'white' : 'black')

/** The number a game from `fen` begins at, and whether Black moves first: for a list of its moves. */
export function startOf(fen?: string | null): { move: number; black: boolean } {
  const offset = plyOffset(fen)
  return { move: Math.floor(offset / 2) + 1, black: offset % 2 === 1 }
}

/** The moves in SAN. */
export function sans(moves: string[], fen?: string | null): string[] {
  const game = new Chess(fen ?? undefined)
  return moves.map((uci) => game.move(toMove(uci)).san)
}

/** "1. e4 e5 2. Nf3" from SAN moves, numbered from the start. */
export function numbered(moves: string[]): string {
  return moves.map((san, i) => (i % 2 === 0 ? `${i / 2 + 1}. ${san}` : san)).join(' ')
}

/** "12. Nf3" or "12... Nf6" for the move at 0-based ply index `index`, of a game from the start or from `fen`. */
export function moveLabel(index: number, san: string, fen?: string | null): string {
  const n = index + plyOffset(fen)
  return `${Math.floor(n / 2) + 1}.${n % 2 === 0 ? '' : '..'} ${san}`
}

export const other = (side: Side): Side => (side === 'white' ? 'black' : 'white')

/** The game as PGN: `moves` in UCI, from the start or from `fen`, under whatever `headers` are known (White, Black,
 * Date, Result, Event…). Headers with nothing in them are left out. */
export function pgnOf(moves: string[], { fen, headers = {} }: { fen?: string | null; headers?: Record<string, string | null | undefined> } = {}): string {
  const game = gameFrom(moves, fen)
  for (const [name, value] of Object.entries(headers)) if (value) game.setHeader(name, value)
  return game.pgn()
}
