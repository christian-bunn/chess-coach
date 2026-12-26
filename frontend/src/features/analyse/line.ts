import { Chess, DEFAULT_POSITION, validateFen, type Move, type Square } from 'chess.js'
import type { Side } from '../../board/game'
import { readPgn } from './api'
import { EMPTY, MOST, goTo, goToPlace, last, lineOf, movesText, placeText, readMoves, type Tree } from './tree'

/** The board an address asks for: ?fen= and ?moves= (UCI, with commas, and any variations in brackets after the move
 * they're instead of), ?at= which of them is on the board (tree.ts, placeText). */
export function fromQuery(query: URLSearchParams): Tree {
  const asked = query.get('fen')
  let fen: string | undefined
  try {
    if (asked) fen = position(asked).fen
  } catch {
    return EMPTY // not a position the board can show, so its moves mean nothing either
  }
  const { tree } = readMoves(query.get('moves') ?? '', fen)
  const at = query.get('at')
  if (query.has('line')) return withSideLine(tree, query)
  return at === null ? last(tree) : goToPlace(tree, at)
}

/** An address from when the board held only one other line: ?line= says how many moves in it leaves the main one, and
 * its own ("12:e2e4,e7e5"). ?at= counts along it, or along the main line with ?main=1. Boards were saved like this. */
function withSideLine(tree: Tree, query: URLSearchParams): Tree {
  const main = lineOf(last(tree)).map((id) => tree.moves[id].uci)
  const [leaves, others = ''] = query.get('line')!.split(':')
  const from = Math.min(main.length, Math.max(0, Number(leaves) || 0))
  // At the end of the main line there's no move for it to be instead of: it goes on from there.
  const both = from < main.length ? [...main.slice(0, from + 1), `(${others})`, ...main.slice(from + 1)] : [...main, others]
  const found = readMoves(both.join(), tree.fen).tree
  let end = goTo(found, lineOf(found)[from - 1] ?? 0)
  if (query.get('main') === null) {
    for (const uci of others.split(',')) {
      const next = end.moves[end.at].next.find((id) => end.moves[id].uci === uci)
      if (next !== undefined) end = goTo(end, next)
    }
  }
  const line = lineOf(end)
  const at = query.has('at') ? Number(query.get('at')) || 0 : line.length
  return goTo(found, line[Math.min(line.length, at) - 1] ?? 0)
}

export function toQuery(t: Tree, facing: Side): string {
  const query = new URLSearchParams()
  if (t.fen) query.set('fen', t.fen)
  if (t.moves.length > 1) query.set('moves', movesText(t))
  // The empty board says so too: a bare address is only a way in, and shows whatever was on the board last.
  if (t.moves.length > 1 || !t.fen) query.set('at', placeText(t))
  if (facing === 'black') query.set('side', facing)
  // Commas, slashes and brackets are fine in an address, and much easier to read.
  return `?${query.toString().replace(/%2C/g, ',').replace(/%2F/g, '/').replace(/%28/g, '(').replace(/%29/g, ')')}`
}

/** A saved address as it would be written now, so one from before is known for the same board. */
export function rewritten(to: string): string {
  if (!/[?&]line=/.test(to)) return to
  const query = new URLSearchParams(to.split('?')[1])
  return `/analyse${toQuery(fromQuery(query), query.get('side') === 'black' ? 'black' : 'white')}`
}

/** Something pasted in, ready for the board. */
export interface Pasted {
  tree: Tree
  /** What the student should know about it, if it couldn't all be read. */
  note?: string
}

/** A position or a game pasted in: a FEN, a PGN, or just moves. Throws an Error to show if it's none of those. */
export async function parse(text: string): Promise<Pasted> {
  const clean = text.trim()
  if (!clean) throw new Error('Paste a position (FEN) or a game (PGN) first.')
  if (/^\S+\s+[wb](\s|$)/.test(clean) && clean.split('\n').length === 1) {
    const [pieces, turn, castling = '-', square = '-', half = '0', full = '1'] = clean.split(/\s+/)
    return { tree: position([pieces, turn, castling, square, half, full].join(' ')) }
  }
  // The page's own reader is quick, but leaves variations out and trips over ordinary files: two comments in a row, or
  // several games. The coach's own copes with all of that.
  if (!clean.includes('(')) {
    const game = new Chess()
    let history: Move[] | null = null
    try {
      game.loadPgn(clean)
      history = game.history({ verbose: true })
    } catch {
      // the other reader, then
    }
    if (history?.length === 0) throw new Error("There are no moves in that. A game's moves look like 1. e4 e5 2. Nf3.")
    if (history) return { tree: fits(history.map((m) => m.lan).join(), position(history[0].before).fen) }
  }
  const { tree, fen, cut } = await readPgn(clean)
  return {
    tree: fits(tree, fen ? position(fen).fen : undefined),
    note: cut === 0 ? undefined
      : cut === 1 ? 'One of the variations has a move that can’t be played, so it stops before it. The rest is all here.'
        : `${cut} of the variations have a move that can’t be played, so they stop before it. The rest is all here.`,
  }
}

function fits(moves: string, fen?: string): Tree {
  const { tree, full } = readMoves(moves, fen)
  if (full) throw new Error(`That game has more than ${MOST.toLocaleString('en-GB')} moves, with its variations, which is more than this board holds.`)
  return last(tree)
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
export function position(asked: string): Tree {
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
