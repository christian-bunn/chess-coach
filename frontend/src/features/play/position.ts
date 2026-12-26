import { Chess, DEFAULT_POSITION, validateFen } from 'chess.js'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { gameFrom } from '../../board/game'

// Positions to start a game from: reading one that's been pasted (FEN), and whether a game can start there.

/** What a position says when only the pieces, or the pieces and a bit more, were copied. */
const REST = ['w', '-', '-', '0', '1']
/** Where the king and the rook have to be for each kind of castling to be possible still. */
const CASTLING = { K: ['e1', 'h1', 'w'], Q: ['e1', 'a1', 'w'], k: ['e8', 'h8', 'b'], q: ['e8', 'a8', 'b'] } as const

/** The position in `text`, tidied up, or what's wrong with it. */
export function readPosition(text: string): { fen: string } | { problem: string } {
  const given = text.trim().split(/\s+/)
  const whole = [...given, ...REST.slice(given.length - 1)].join(' ')
  const { ok, error = '' } = validateFen(whole)
  if (!ok) {
    if (/king/.test(error)) return { problem: 'Each side needs one king, and only one.' }
    if (/pawns/.test(error)) return { problem: 'There’s a pawn on the first or the last row, where a pawn can’t be.' }
    return { problem: 'That isn’t a position we can read. Check that all of it was copied.' }
  }
  const game = new Chess(whole)
  // Board editors often leave castling switched on when the king or the rook has gone, which can't be.
  const parts = game.fen().split(' ')
  const can = (right: string) => {
    const [king, rook, color] = CASTLING[right as keyof typeof CASTLING]
    const [k, r] = [game.get(king), game.get(rook)]
    return k?.type === 'k' && k.color === color && r?.type === 'r' && r.color === color
  }
  if (parts[2] !== '-') parts[2] = [...parts[2]].filter(can).join('') || '-'
  return { fen: parts.join(' ') }
}

/** Whether `fen` is only the normal starting position, which makes an ordinary game. */
export const isNormalStart = (fen: string) => fen === DEFAULT_POSITION

/** Why there's nothing to play for in the position on `game`, or null if there is. */
function overAlready(game: Chess): string | null {
  const over = (why: string) => `The game is already over here: ${why}.`
  if (game.isCheckmate()) return over('it’s checkmate')
  if (game.isStalemate()) return over('it’s stalemate, a draw')
  if (game.isInsufficientMaterial()) return over('neither side has enough left to checkmate')
  if (game.isThreefoldRepetition()) return over('this position has come up three times, so it’s a draw')
  if (game.isDrawByFiftyMoves()) return over('50 moves have gone by with nothing taken and no pawn moved, so it’s a draw')
  return null
}

export interface StartingPoint {
  /** The board to show, if the position makes sense. */
  game: Chess | null
  /** Why a game can't start here, or null if it can (or it isn't known yet). */
  problem: string | null
  /** The server is still being asked whether the position is a possible one. */
  checking: boolean
}

/** Whether a game can start after `moves` from `fen` (null: the normal start). A position that was set up is the
 * engine's to refuse, so it's asked. `again`: ask once more when this changes (the server is back). */
export function useStartingPoint(fen: string | null, moves: string[], again: unknown): StartingPoint {
  const key = fen === null ? null : `${fen}|${moves.join()}`
  const [answer, setAnswer] = useState<{ key: string; problem: string | null } | null>(null)
  let game: Chess | null = null
  try {
    game = gameFrom(moves, fen)
  } catch {
    // not a position; said below
  }
  const problem = game ? overAlready(game) : 'That isn’t a position we can read.'
  useEffect(() => {
    if (key === null || problem !== null) return
    const controller = new AbortController()
    setAnswer(null)
    // A moment later, so that typing one in doesn't ask about every letter.
    const timer = setTimeout(() => {
      api.analyze(moves, controller.signal, fen).then(
        () => !controller.signal.aborted && setAnswer({ key, problem: null }),
        (e: Error) => !controller.signal.aborted && setAnswer({ key, problem: e.message }),
      )
    }, 200)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
    // The key says which position it is; `moves` may be a new list each time.
  }, [key, problem, again])
  if (key === null || problem !== null) return { game, problem, checking: false }
  return { game, problem: answer?.key === key ? answer.problem : null, checking: answer?.key !== key }
}
