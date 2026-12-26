import type { Side } from './game'

/** The analysis board's address for a line of moves (UCI), from the start or from `fen`, with `at` of them on the
 * board (all of them if it's left out) and the board facing `side`. Any page can link to it: "Analyse this". */
export function analyseAddress({ moves = [], fen, at, side }: { moves?: string[]; fen?: string; at?: number; side?: Side }): string {
  const query = new URLSearchParams()
  if (fen) query.set('fen', fen)
  if (moves.length) query.set('moves', moves.join(','))
  if (moves.length && at !== undefined) query.set('at', String(Math.max(0, Math.min(moves.length, at))))
  if (side === 'black') query.set('side', side)
  // Commas and slashes are fine in an address, and much easier to read.
  return `/analyse${query.size ? `?${query.toString().replace(/%2C/g, ',').replace(/%2F/g, '/')}` : ''}`
}
