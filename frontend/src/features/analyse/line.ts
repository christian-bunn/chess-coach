import { Chess, DEFAULT_POSITION, validateFen } from 'chess.js'
import { gameFrom, type Side } from '../../board/game'

/** What's on the analysis board. There's the main line, and at most one other line that leaves it partway: trying
 * something else never loses the game being looked at. */
export interface Line {
  /** Where the moves start from, if not the normal starting position. */
  fen?: string
  main: string[]
  /** Another way from the position after `from` of the main line's moves. */
  side: { from: number; moves: string[] } | null
  /** How many moves are on the board: along the side line if there's one and `aside`, otherwise the main line. */
  at: number
  aside: boolean
}

export const EMPTY: Line = { main: [], side: null, at: 0, aside: false }

/** The moves of the line being looked at, from the start. */
export const movesOf = (l: Line): string[] => (l.aside && l.side ? [...l.main.slice(0, l.side.from), ...l.side.moves] : l.main)
/** The moves on the board. */
export const played = (l: Line): string[] => movesOf(l).slice(0, l.at)

/** `uci` played on the board: on along the line if it's the next move there, a line of its own otherwise. */
export function play(l: Line, uci: string): Line {
  const moves = movesOf(l)
  if (moves[l.at] === uci) return { ...l, at: l.at + 1 }
  if (!l.aside && l.at === l.main.length) return { ...l, main: [...l.main, uci], at: l.at + 1 }
  const from = l.aside && l.side ? Math.min(l.side.from, l.at) : l.at
  // Back on the main line's own move: that's where they are.
  if (l.aside && l.main[l.at] === uci && l.at === from) return { ...l, aside: false, at: l.at + 1 }
  return { ...l, side: { from, moves: [...moves.slice(from, l.at), uci] }, aside: true, at: l.at + 1 }
}

export const step = (l: Line, at: number): Line => ({ ...l, at: Math.max(0, Math.min(movesOf(l).length, at)) })

/** Back to the main line, where the side line left it. */
export const rejoin = (l: Line): Line => (l.side ? { ...l, aside: false, at: l.side.from } : l)
/** The side line becomes the main one. */
export const promote = (l: Line): Line => ({ ...l, main: movesOf(l), side: null, aside: false })

/** Only the moves that are legal, one after another. */
function legal(moves: string[], fen?: string): string[] {
  const game = new Chess(fen)
  const kept: string[] = []
  for (const uci of moves) {
    try {
      game.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
    } catch {
      break
    }
    kept.push(uci)
  }
  return kept
}
const list = (text: string | null) => (text ?? '').split(',').filter((m) => /^[a-h][1-8][a-h][1-8][qrbn]?$/.test(m)).slice(0, 1000)

/** The board an address asks for: ?fen= and ?moves= (UCI, with commas), ?at= how many of them are played, ?line=
 * a side line ("12:e2e4,e7e5"). */
export function fromQuery(query: URLSearchParams): Line {
  const asked = query.get('fen')
  const fen = asked && asked !== DEFAULT_POSITION && validateFen(asked).ok ? asked : undefined
  const main = legal(list(query.get('moves')), fen)
  const [leaves, others] = (query.get('line') ?? '').split(':')
  const from = Math.min(main.length, Math.max(0, Number(leaves) || 0))
  const other = others ? legal([...main.slice(0, from), ...list(others)], fen).slice(from) : []
  const side = other.length > 0 ? { from, moves: other } : null
  const aside = side !== null && query.get('main') === null
  const line: Line = { fen, main, side, at: 0, aside }
  return step(line, query.has('at') ? Number(query.get('at')) || 0 : movesOf(line).length)
}

export function toQuery(l: Line, facing: Side): string {
  const query = new URLSearchParams()
  if (l.fen) query.set('fen', l.fen)
  if (l.main.length) query.set('moves', l.main.join(','))
  if (l.side) query.set('line', `${l.side.from}:${l.side.moves.join(',')}`)
  if (l.side && !l.aside) query.set('main', '1')
  if (movesOf(l).length) query.set('at', String(l.at))
  if (facing === 'black') query.set('side', facing)
  // Commas and slashes are fine in an address, and much easier to read.
  return query.size ? `?${query.toString().replace(/%2C/g, ',').replace(/%2F/g, '/').replace(/%3A/g, ':')}` : ''
}

/** A position or a game pasted in: a FEN, a PGN, or just moves. Throws an Error to show if it's none of those. */
export function parse(text: string): Line {
  const clean = text.trim()
  if (!clean) throw new Error('Paste a position (FEN) or a game (PGN) first.')
  if (/^\S+\s+[wb](\s|$)/.test(clean) && clean.split('\n').length === 1) {
    const [pieces, turn, castling = '-', square = '-', half = '0', full = '1'] = clean.split(/\s+/)
    return position([pieces, turn, castling, square, half, full].join(' '))
  }
  const game = new Chess()
  try {
    game.loadPgn(clean)
  } catch {
    throw new Error("We couldn't read that. A position is one line of FEN; a game is its moves, like 1. e4 e5 2. Nf3.")
  }
  const history = game.history({ verbose: true })
  if (history.length === 0) throw new Error("There are no moves in that. A game's moves look like 1. e4 e5 2. Nf3.")
  const fen = history[0].before === DEFAULT_POSITION ? undefined : history[0].before
  return { ...EMPTY, fen, main: history.map((m) => m.lan), at: history.length }
}

/** A position to start from. Throws an Error to show if it can't be one. */
export function position(fen: string): Line {
  const { ok, error = '' } = validateFen(fen)
  if (!ok) throw new Error(why(error))
  const game = new Chess(fen)
  // The side that has just moved can't have left its king in check.
  const turned = fen.split(' ')
  turned[1] = game.turn() === 'w' ? 'b' : 'w'
  turned[3] = '-'
  if (new Chess(turned.join(' ')).inCheck()) {
    throw new Error(`${game.turn() === 'w' ? 'White' : 'Black'} could take the king. Change whose move it is, or move a piece.`)
  }
  return { ...EMPTY, fen: fen === DEFAULT_POSITION ? undefined : fen }
}

function why(error: string): string {
  if (/white king/.test(error)) return 'White needs exactly one king.'
  if (/black king/.test(error)) return 'Black needs exactly one king.'
  if (/pawn/.test(error)) return "Pawns can't stand on the first or last row."
  return "That isn't a position we can read. Check it's a whole line of FEN."
}

export const boardOf = (l: Line): Chess => gameFrom(played(l), l.fen)
