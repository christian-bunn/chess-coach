import { Chess } from 'chess.js'
import { toMove } from '../../board/game'

/** The explorer's address with `moves` (UCI) on the path and `at` of them on the board. */
export const addressOf = (moves: string[], at: number) => `/learn/explorer?moves=${moves.join(',')}&at=${at}`

/** The moves an address asks for, as far as they're legal, and how many of them to play (all, if it doesn't say).
 * Null if it asks for none: then it's the list of openings. */
export function askedFor(query: URLSearchParams): { moves: string[]; at: number } | null {
  const text = query.get('moves')
  if (text === null) return null
  const game = new Chess()
  const moves: string[] = []
  for (const uci of text.split(',').slice(0, 1000)) {
    try {
      game.move(toMove(uci))
    } catch {
      break
    }
    moves.push(uci)
  }
  const at = parseInt(query.get('at') ?? '', 10)
  return { moves, at: Number.isNaN(at) ? moves.length : Math.max(0, Math.min(moves.length, at)) }
}
