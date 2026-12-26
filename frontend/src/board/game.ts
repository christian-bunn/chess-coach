import { Chess } from 'chess.js'
import type { Eval, MoveGrade } from '../api'

export type Side = 'white' | 'black'

export interface Ply {
  uci: string
  san: string
  grade: MoveGrade | null
}

/** The game as it stood when the review was opened. Practising moves in the review doesn't change it. */
export interface ReviewSnapshot {
  plies: Ply[]
  evals: (Eval | null)[]
  userColor: Side
  /** How the game ended, or null if it's still going. */
  result: string | null
}

/** "e7e8q" as chess.js takes it. */
export function toMove(uci: string) {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }
}

/** Where a move went from and to, for highlighting it or drawing it. */
export const squaresOf = (uci: string) => ({ from: uci.slice(0, 2), to: uci.slice(2, 4) })

/** The game after `moves` (UCI), from the start or from `fen`. */
export function gameFrom(moves: string[], fen?: string): Chess {
  const game = new Chess(fen)
  for (const uci of moves) game.move(toMove(uci))
  return game
}

export function buildGame(plies: Ply[]): Chess {
  return gameFrom(plies.map((p) => p.uci))
}

/** The moves in SAN. */
export function sans(moves: string[], fen?: string): string[] {
  const game = new Chess(fen)
  return moves.map((uci) => game.move(toMove(uci)).san)
}

/** "1. e4 e5 2. Nf3" from SAN moves, numbered from the start. */
export function numbered(moves: string[]): string {
  return moves.map((san, i) => (i % 2 === 0 ? `${i / 2 + 1}. ${san}` : san)).join(' ')
}

/** "12. Nf3" or "12... Nf6" for the move at 0-based ply index `index`. */
export function moveLabel(index: number, san: string): string {
  return `${Math.floor(index / 2) + 1}.${index % 2 === 0 ? '' : '..'} ${san}`
}

export const other = (side: Side): Side => (side === 'white' ? 'black' : 'white')

/** The game as PGN: `moves` in UCI, from the start or from `fen`, under whatever `headers` are known (White, Black,
 * Date, Result, Event…). Headers with nothing in them are left out. */
export function pgnOf(moves: string[], { fen, headers = {} }: { fen?: string; headers?: Record<string, string | null | undefined> } = {}): string {
  const game = gameFrom(moves, fen)
  for (const [name, value] of Object.entries(headers)) if (value) game.setHeader(name, value)
  return game.pgn()
}
