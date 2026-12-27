import type { Side } from '../../board/game'
import type { GameSummary } from '../games/api'
import type { Best, Round } from './api'

export const CHOOSE = '/analyse/guess'
export const addressOf = (id: string, side: Side) => `${CHOOSE}/${encodeURIComponent(id)}?side=${side}`

export const nameOf = (side: Side) => (side === 'white' ? 'White' : 'Black')

/** Who played, White first. A game from a PGN file may not be the student's own, so there the other player goes by
 * name, or by their side in a game brought in before the name was kept. */
export function players(game: GameSummary): string {
  const mine = game.source === 'pgn' ? game.player || nameOf(game.color) : 'You'
  const them = `${game.opponent}${game.opponent_rating ? ` (${game.opponent_rating})` : ''}`
  return game.color === 'white' ? `${mine} v ${them}` : `${them} v ${mine}`
}

/** "1-0", or null when the game has no result. */
export function resultOf({ outcome, color }: GameSummary): string | null {
  if (!outcome) return null
  return outcome === 'draw' ? '½-½' : (outcome === 'win') === (color === 'white') ? '1-0' : '0-1'
}

export const scoreOf = (best: Best) => `${best.score} of ${best.of}${best.finished ? '' : ', stopped early'}`

export const countOf = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

/** What a guess is worth, a line each. */
export const scheme = (points: Round['points']) => [
  { points: points.same, for: 'the game’s move, or a better one' },
  { points: points.equal, for: 'one that’s as good' },
  { points: points.little, for: 'one that’s a little worse' },
  { points: points.clear, for: 'one that’s clearly worse' },
]
