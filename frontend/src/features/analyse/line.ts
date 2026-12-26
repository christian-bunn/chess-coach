import { Chess, DEFAULT_POSITION, validateFen, type Square } from 'chess.js'
import { gameFrom, type Side } from '../../board/game'
import { readPgn } from './api'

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
  // The first move of the other line, played where it leaves this one: that's where they are, with the rest of it.
  if (!l.aside && l.side && l.at === l.side.from && l.side.moves[0] === uci) return { ...l, aside: true, at: l.at + 1 }
  if (!l.aside && l.at === l.main.length) return { ...l, main: [...l.main, uci], at: l.at + 1 }
  const from = l.aside && l.side ? Math.min(l.side.from, l.at) : l.at
  // Back on the main line's own move: that's where they are.
  if (l.aside && l.main[l.at] === uci && l.at === from) return { ...l, aside: false, at: l.at + 1 }
  return { ...l, side: { from, moves: [...moves.slice(from, l.at), uci] }, aside: true, at: l.at + 1 }
}

export const step = (l: Line, at: number): Line => ({ ...l, at: Math.max(0, Math.min(movesOf(l).length, at)) })

/** Back to the main line, where the side line left it. */
export const rejoin = (l: Line): Line => (l.side ? { ...l, aside: false, at: l.side.from } : l)
/** The side line becomes the main one, and what it replaces becomes the side line. */
export function promote(l: Line): Line {
  if (!l.side) return l
  const { from, moves } = l.side
  const rest = l.main.slice(from)
  return { ...l, main: [...l.main.slice(0, from), ...moves], side: rest.length ? { from, moves: rest } : null, aside: false }
}
/** Without the side line. */
export const drop = (l: Line): Line => (l.side ? { ...l, side: null, aside: false, at: l.aside ? Math.min(l.at, l.side.from) : l.at } : l)

/** Without anything after the position on the board: the moves that follow it, and a side line that leaves from it or
 * later. */
export function cut(l: Line): Line {
  if (l.aside && l.side && l.at > l.side.from) return { ...l, side: { ...l.side, moves: l.side.moves.slice(0, l.at - l.side.from) } }
  return { ...l, main: l.main.slice(0, l.at), side: l.side && l.side.from < l.at ? l.side : null, aside: false }
}

/** Whether going from `l` to `next` leaves out moves that were in the side line. There's only room for one, so trying
 * something else in another place takes its place. */
export function loses(l: Line, next: Line): boolean {
  if (!l.side) return false
  const { from, moves } = l.side
  return !next.side || next.side.from !== from || moves.some((uci, i) => next.side!.moves[i] !== uci)
}

/** The line that isn't being looked at, from where the two part, or null if there's only one. */
export function otherLine(l: Line): { from: number; moves: string[] } | null {
  if (!l.side) return null
  const moves = l.aside ? l.main.slice(l.side.from) : l.side.moves
  return moves.length ? { from: l.side.from, moves } : null
}
/** The other line, with the first `n` of its own moves played. */
export const across = (l: Line, n: number): Line => (l.side ? { ...l, aside: !l.aside, at: l.side.from + n } : l)

/** The moves on from `game`'s position, each with its number where it needs one: ["12. Nf3", "Nc6", "13. Bb5"]. */
export function withNumbers(sans: string[], start: { move: number; black: boolean }): string[] {
  return sans.map((san, i) => {
    const ply = i + (start.black ? 1 : 0)
    const number = start.move + Math.floor(ply / 2)
    return ply % 2 === 0 ? `${number}. ${san}` : i === 0 ? `${number}… ${san}` : san
  })
}
export const startOf = (game: Chess) => ({ move: game.moveNumber(), black: game.turn() === 'b' })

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
  let fen: string | undefined
  try {
    if (asked) fen = position(asked).fen
  } catch {
    return EMPTY // not a position the board can show, so its moves mean nothing either
  }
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
  // The empty board says so too: a bare address is only a way in, and shows whatever was on the board last.
  if (movesOf(l).length || !l.fen) query.set('at', String(l.at))
  if (facing === 'black') query.set('side', facing)
  // Commas and slashes are fine in an address, and much easier to read.
  return `?${query.toString().replace(/%2C/g, ',').replace(/%2F/g, '/').replace(/%3A/g, ':')}`
}

/** A position or a game pasted in: a FEN, a PGN, or just moves. Throws an Error to show if it's none of those. */
export async function parse(text: string): Promise<Line> {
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
    // Ordinary files trip that reader up: two comments in a row, or several games. The coach's own copes with more.
    const { moves, fen } = await readPgn(clean)
    return { ...(fen ? position(fen) : EMPTY), main: moves, at: moves.length }
  }
  const history = game.history({ verbose: true })
  if (history.length === 0) throw new Error("There are no moves in that. A game's moves look like 1. e4 e5 2. Nf3.")
  return { ...position(history[0].before), main: history.map((m) => m.lan), at: history.length }
}

/** Which ways of castling (as in a FEN: KQkq) the pieces allow: a king and a rook still on their first squares. */
export function castlingOn(at: (square: Square) => string | undefined): string {
  const can = (king: Square, side: string, rook: Square) => at(king) === `${side}K` && at(rook) === `${side}R`
  return (
    (can('e1', 'w', 'h1') ? 'K' : '') + (can('e1', 'w', 'a1') ? 'Q' : '') + (can('e8', 'b', 'h8') ? 'k' : '') + (can('e8', 'b', 'a8') ? 'q' : '')
  )
}

/** A position to start from, without any castling or taking in passing that its pieces don't allow (the engine won't
 * look at one that claims them). Throws an Error to show if it can't come up in a game. */
export function position(asked: string): Line {
  const { ok, error = '' } = validateFen(asked)
  if (!ok) throw new Error(why(error))
  const fields = asked.trim().split(/\s+/)
  for (const [side, own] of [['White', /[KQRBNP]/g], ['Black', /[kqrbnp]/g]] as const) {
    const pieces = fields[0].match(own) ?? []
    if (pieces.filter((p) => p.toLowerCase() === 'p').length > 8) throw new Error(`${side} has more than eight pawns.`)
    if (pieces.length > 16) throw new Error(`${side} has more than sixteen pieces.`)
  }
  const loose = new Chess(asked, { skipValidation: true })
  const allowed = castlingOn((square) => {
    const piece = loose.get(square)
    return piece && piece.color + piece.type.toUpperCase()
  })
  fields[2] = [...allowed].filter((right) => fields[2].includes(right)).join('') || '-'
  const game = new Chess(fields.join(' '))
  const fen = game.fen()
  const king = game.findPiece({ type: 'k', color: game.turn() })[0]
  if (game.attackers(king, game.turn() === 'w' ? 'b' : 'w').length > 2) {
    throw new Error(`${game.turn() === 'w' ? 'White' : 'Black'} is in check from more than two pieces, which can't happen.`)
  }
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
