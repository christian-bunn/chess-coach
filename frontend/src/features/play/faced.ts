import { moveLabel, type Ply } from '../../board/game'
import type { Faced } from './api'

// A bot that opens as the student's own opponents did (backend/app/faced.py): what the page says about its moves.

/** Where one of the bot's moves came from. `at`: how many moves there were once it was played. */
export interface FacedMove extends Faced {
  at: number
}

/** The same rule as the backend's FEWEST_GAMES: from two games on, there's something to go by. */
export const FEWEST_GAMES = 2

/** What a game that follows the student's opponents begins by saying. */
export const facedIntro = (bot: string, opening?: string) =>
  opening
    ? `${bot} will go along with the ${opening}, then answer as your own opponents did for as long as your games go.`
    : `${bot} will answer as your own opponents did, for as long as your games go.`

/**
 * The line about the bot's latest move, with `at` moves on the board: how many of the student's games had it. The first
 * move with none to go by says that the bot is on its own from there; after that there's nothing to say, unless the
 * game comes back to a position they know.
 */
export function facedLine(moves: FacedMove[], plies: Ply[], at: number, fen: string | null, bot: string): string | null {
  const move = moves.find((m) => m.at === at || m.at === at - 1) // still there once the student has replied
  const san = move && plies[move.at - 1]?.san
  if (!move || !san) return null
  const label = moveLabel(move.at - 1, san, fen)
  if (move.games > 0) return `${label}: played in ${move.games} of your ${move.of} games that got here.`
  if (move !== moves.find((m) => m.games === 0)) return null
  const why = move.of === 0 ? 'none of your games got this far' : move.of === 1 ? 'only one of your games got this far' : 'your games ended here'
  return `From ${label} on, it’s ${bot}’s own game: ${why}.`
}
