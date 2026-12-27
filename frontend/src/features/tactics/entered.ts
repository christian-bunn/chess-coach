import type { Chess, PieceSymbol, Square } from 'chess.js'
import { gameFrom, plyOffset, sans } from '../../board/game'
import type { TacticsPuzzle } from './api'

// "Calculate first": a whole line is entered while the pieces stay where they are, and then compared with the
// puzzle's. `line` is always what was entered (UCI), from the student's first move on: line[0] is their answer to
// moves[0], line[1] the reply they expect, and so on, so line[i] stands beside moves[i + 1].

/** How a line compares with the puzzle's. `seen`: how many of its moves are the puzzle's own, counted from the first.
 * `ends`, what comes after those: nothing, because that's all of the puzzle (whole; anything entered beyond its end
 * doesn't matter); nothing yet (short); a different move of the student's (mine), which may still be good; or a
 * different reply from the one that's played (reply). */
export function compareLine(moves: string[], line: string[]): { seen: number; ends: 'whole' | 'short' | 'mine' | 'reply' } {
  const wanted = moves.slice(1)
  let seen = 0
  while (seen < wanted.length && line[seen] === wanted[seen]) seen++
  if (seen === wanted.length) return { seen, ends: 'whole' }
  if (seen >= line.length) return { seen, ends: 'short' }
  return { seen, ends: seen % 2 === 0 ? 'mine' : 'reply' }
}

/** The position the line has reached, which isn't on the board. */
export const reached = (puzzle: TacticsPuzzle, line: string[]): Chess => gameFrom([puzzle.moves[0], ...line], puzzle.fen)

/** What touching a square does: `from` is the square a move is being entered from, `uci` a move that's complete. */
export interface Tap { from: string | null; uci?: string; refusal?: string }

/** A square touched while a line is being entered, in the position it has reached. `ahead`: moves have been entered, so
 * that position isn't the one on the board. A pawn that gets to the end becomes a queen; that can be changed after. */
export function tapSquare(game: Chess, from: string | null, square: string, ahead: boolean): Tap {
  const refuse = (refusal: string): Tap => ({ from: null, refusal })
  const theres = ahead ? 'There’d be' : 'There’s'
  if (!game.moves().length) return refuse(game.isCheckmate() ? 'That would be checkmate, so the line ends there.' : 'The game would be over, so the line ends there.')
  if (from === square) return { from: null }
  const piece = game.get(square as Square)
  if (piece?.color === game.turn()) return { from: square }
  if (from === null) {
    if (!piece) return refuse(`${theres} nothing on ${square}.`)
    const [turn, owner] = piece.color === 'b' ? ['White', 'Black'] : ['Black', 'White']
    return refuse(`${ahead ? 'It would be' : 'It’s'} ${turn} to move, and that piece is ${owner}’s.`)
  }
  const move = game.moves({ square: from as Square, verbose: true }).find((m) => m.to === square)
  if (move) return { from: null, uci: `${from}${square}${move.promotion ? 'q' : ''}` }
  return refuse(whyNot(game, from as Square, square as Square, ahead))
}

const NAMES: Record<PieceSymbol, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }

/** Why a move that isn't legal can't be played. It says what's in the way of this one, and nothing about any other. */
function whyNot(game: Chess, from: Square, to: Square, ahead: boolean): string {
  const theres = ahead ? 'There’d be' : 'There’s'
  const { type, color } = game.get(from)!
  const across = to.charCodeAt(0) - from.charCodeAt(0)
  const up = Number(to[1]) - Number(from[1])
  const [wide, tall] = [Math.abs(across), Math.abs(up)]
  const straight = across === 0 || up === 0
  const diagonal = wide === tall
  const forward = color === 'w' ? up : -up
  if (type === 'k' && wide === 2 && up === 0 && from === (color === 'w' ? 'e1' : 'e8')) return ahead ? 'Castling wouldn’t be possible there.' : 'Castling isn’t possible here.'
  const twoSteps = across === 0 && forward === 2 && from[1] === (color === 'w' ? '2' : '7')
  const moves = {
    p: (forward === 1 && wide <= 1) || twoSteps,
    n: wide * tall === 2,
    b: diagonal,
    r: straight,
    q: straight || diagonal,
    k: wide <= 1 && tall <= 1,
  }[type]
  if (!moves) return `A ${NAMES[type]} doesn’t move like that.`
  if (type !== 'n') {
    // Everything on the way there; for a pawn going straight on, the last square too.
    const steps = Math.max(wide, tall) - (type === 'p' && across === 0 ? 0 : 1)
    for (let i = 1; i <= steps; i++) {
      const square = `${String.fromCharCode(from.charCodeAt(0) + Math.sign(across) * i)}${Number(from[1]) + Math.sign(up) * i}`
      const there = game.get(square as Square)
      if (there?.type === 'k') return ahead ? 'The king would be in the way.' : 'The king is in the way.'
      if (there) return `${theres} a ${NAMES[there.type]} in the way.`
    }
  }
  if (type === 'p' && across !== 0 && !game.get(to)) return `${theres} nothing to take on ${to}.`
  if (type === 'k') return `The king would be in check on ${to}.`
  if (game.inCheck()) return ahead ? 'The king would be in check, and that wouldn’t stop it.' : 'The king is in check, and that doesn’t stop it.'
  return 'That would leave the king in check.'
}

export interface Entered { san: string; /** "27." or "27...", where a reader needs it. */ number: string; mine: boolean }

/** The line as it's written down: 27.Rxb6 Rxc1+ 28.Rxc1. */
export function written(puzzle: TacticsPuzzle, line: string[]): Entered[] {
  return sans([puzzle.moves[0], ...line], puzzle.fen).slice(1).map((san, i) => {
    const n = numberAt(puzzle, i)
    return { san, number: i === 0 || !n.endsWith('...') ? n : '', mine: i % 2 === 0 }
  })
}

function numberAt(puzzle: TacticsPuzzle, i: number): string {
  const n = i + 1 + plyOffset(puzzle.fen)
  return `${Math.floor(n / 2) + 1}${n % 2 === 0 ? '.' : '...'}`
}

/** "27...Rxc1+ comes instead of 27...Qxb6." for the reply at line[i], which wasn't the one that's played. */
export function unforeseen(puzzle: TacticsPuzzle, line: string[], i: number): string {
  const before = puzzle.moves.slice(1, i + 1)
  const say = (uci: string) => `${numberAt(puzzle, i)}${written(puzzle, [...before, uci])[i].san}`
  return `${say(puzzle.moves[i + 1])} comes instead of ${say(line[i])}.`
}

const KEY = 'chess-coach.tactics.calculate'

export function calculatesFirst(): boolean {
  try {
    return localStorage.getItem(KEY) === 'on'
  } catch {
    return false
  }
}

export function keepCalculating(on: boolean) {
  try {
    localStorage.setItem(KEY, on ? 'on' : 'off')
  } catch {
    // It holds until the page is left.
  }
}
