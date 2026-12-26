import { Chess } from 'chess.js'
import { gameFrom, toMove } from '../../board/game'

/** One move on the analysis board, and where it can go on from there. */
export interface Move {
  uci: string
  san: string
  /** How many moves lead to it, itself included. */
  ply: number
  /** The move before it, by its place in Tree.moves. */
  parent: number
  /** The moves played after it: the main continuation first, then the others in the order they were tried. */
  next: readonly number[]
}

/** What's on the analysis board: every move that has been tried, each knowing the one before it, and which of them the
 * board shows. Trying something else never loses what was there. */
export interface Tree {
  /** Where the moves start from, if not the normal starting position. */
  fen?: string
  /** The first isn't a move but the position they start from. A move always comes later than the one before it. */
  moves: readonly Move[]
  /** The move on the board: its place in `moves`, 0 for the start. */
  at: number
}

/** More than anyone looks at in one go, and few enough that the address and the list of moves stay quick. */
export const MOST = 3000
export const FULL =
  `This board is full: it holds ${MOST.toLocaleString('en-GB')} moves, with every line counted. Delete a line you don’t need to make room.`

const START: Move = { uci: '', san: '', ply: 0, parent: -1, next: [] }
export const EMPTY: Tree = { moves: [START], at: 0 }

/* Finding the way */

/** The moves that lead to `id`, itself included, in order. */
export function pathTo(t: Tree, id = t.at): number[] {
  const path: number[] = []
  for (let i = id; i > 0; i = t.moves[i].parent) path.push(i)
  return path.reverse()
}
/** The line being looked at, from the start: the moves on the board, then the main continuation to its end. */
export function lineOf(t: Tree): number[] {
  const line = pathTo(t)
  for (let i = t.moves[t.at].next[0]; i !== undefined; i = t.moves[i].next[0]) line.push(i)
  return line
}
/** The moves on the board (UCI). */
export const played = (t: Tree): string[] => pathTo(t).map((id) => t.moves[id].uci)
export const boardOf = (t: Tree): Chess => gameFrom(played(t), t.fen)

/** Whether there's another move where `id` was played. */
export const hasOthers = (t: Tree, id: number) => id > 0 && t.moves[t.moves[id].parent].next.length > 1
const isAside = (t: Tree, id: number) => t.moves[t.moves[id].parent].next[0] !== id
/** The moves on the way to the board where it left a main continuation. None of them: it's on the main line. */
export const turnings = (t: Tree): number[] => pathTo(t).filter((id) => isAside(t, id))

/* Going somewhere */

export const goTo = (t: Tree, id: number): Tree => (id === t.at || !t.moves[id] ? t : { ...t, at: id })
export const back = (t: Tree): Tree => goTo(t, Math.max(0, t.moves[t.at].parent))
/** On along the main continuation, which in a variation is the variation's own. */
export const forward = (t: Tree): Tree => goTo(t, t.moves[t.at].next[0] ?? t.at)
/** To the position after `ply` moves of the line being looked at. */
export function step(t: Tree, ply: number): Tree {
  const line = lineOf(t)
  return goTo(t, line[Math.min(line.length, ply) - 1] ?? 0)
}
export const last = (t: Tree): Tree => goTo(t, lineOf(t).at(-1) ?? 0)
/** To the main line, where this one left it. */
export const rejoin = (t: Tree): Tree => {
  const [first] = turnings(t)
  return first === undefined ? t : goTo(t, t.moves[first].parent)
}

/* Changing it */

function add(moves: Move[], parent: number, uci: string, san: string): number {
  const id = moves.length
  moves.push({ uci, san, ply: moves[parent].ply + 1, parent, next: [] })
  moves[parent] = { ...moves[parent], next: [...moves[parent].next, id] }
  return id
}
const follow = (moves: readonly Move[], id: number, uci: string) => moves[id].next.find((n) => moves[n].uci === uci)

/** `ucis` played one after another on the board. A move that has been tried there is gone to; any other is a new line
 * beside what's there. Null if there's no room for them. */
export function play(t: Tree, ucis: string[]): Tree | null {
  let at = t.at
  let done = 0
  for (; done < ucis.length; done++) {
    const known = follow(t.moves, at, ucis[done])
    if (known === undefined) break
    at = known
  }
  const fresh = ucis.slice(done)
  if (fresh.length === 0) return goTo(t, at)
  if (t.moves.length - 1 + fresh.length > MOST) return null
  const game = boardOf(goTo(t, at))
  const moves = [...t.moves]
  for (const uci of fresh) at = add(moves, at, uci, game.move(toMove(uci)).san)
  return { ...t, moves, at }
}

/** The variation on the board becomes the main continuation where it leaves the line it's in; with `all`, the line on
 * the board becomes the main line from the start. What it takes the place of stays, as a variation. */
export function promote(t: Tree, all = false): Tree {
  const from = turnings(t).reverse()
  if (from.length === 0) return t
  const moves = [...t.moves]
  for (const id of all ? from : from.slice(0, 1)) {
    const { parent } = moves[id]
    moves[parent] = { ...moves[parent], next: [id, ...moves[parent].next.filter((n) => n !== id)] }
  }
  return { ...t, moves }
}

/** Without the moves that `goes` picks out, or anything after them. */
function without(t: Tree, goes: (id: number) => boolean): Tree {
  const kept = new Map<number, number>([[0, 0]]) // the old place of each move that stays, and its new one
  t.moves.forEach((move, id) => {
    if (id > 0 && kept.has(move.parent) && !goes(id)) kept.set(id, kept.size)
  })
  let at = t.at
  while (!kept.has(at)) at = t.moves[at].parent
  const moves = t.moves.flatMap((move, id) =>
    kept.has(id)
      ? [{ ...move, parent: kept.get(move.parent) ?? -1, next: move.next.flatMap((n) => kept.get(n) ?? []) }]
      : [],
  )
  return { ...t, moves, at: kept.get(at)! }
}
/** Without the move `id` and everything after it. */
export const remove = (t: Tree, id: number): Tree => (id > 0 ? without(t, (i) => i === id) : t)
/** Without anything after the position on the board. */
export const cut = (t: Tree): Tree => without(t, (id) => t.moves[id].parent === t.at)

/* Writing it down */

const OPEN = -1
const CLOSE = -2
/** Every move in the order it's written, as in a book: a move, then in brackets what else was tried there, then on.
 * (With a list of what's left to do and not by calling itself: lines can be nested as deep as anyone likes.) */
function walk(moves: readonly Move[]): number[] {
  const written: number[] = []
  const todo: { id: number; does: 'after' | 'aside' | 'close' }[] = [{ id: 0, does: 'after' }]
  for (let job = todo.pop(); job; job = todo.pop()) {
    if (job.does === 'close') {
      written.push(CLOSE)
    } else if (job.does === 'aside') {
      written.push(OPEN, job.id)
      todo.push({ id: 0, does: 'close' }, { id: job.id, does: 'after' })
    } else {
      const [main, ...others] = moves[job.id].next
      if (main === undefined) continue
      written.push(main)
      todo.push({ id: main, does: 'after' })
      for (const id of others.reverse()) todo.push({ id, does: 'aside' })
    }
  }
  return written
}

const texts = new WeakMap<readonly Move[], string>() // stepping about doesn't change the moves, and it's asked for each time
/** All the moves in one line of text: "e2e4,e7e5(c7c5,g1f3),g1f3". Without variations it's a plain list. */
export function movesText(t: Tree): string {
  let text = texts.get(t.moves)
  if (text === undefined) {
    text = ''
    for (const id of walk(t.moves)) {
      if (id === OPEN) text += '('
      else if (id === CLOSE) text += ')'
      else text += (text === '' || text.endsWith('(') ? '' : ',') + t.moves[id].uci
    }
    texts.set(t.moves, text)
  }
  return text
}

/** The moves in such a text, as far as they're legal: a line stops at the first that isn't. The board is left at the
 * start. `full` if there were too many to keep. */
export function readMoves(text: string, fen?: string): { tree: Tree; full: boolean } {
  // Where each bracket closes. One that was never opened is left out; one that never closes goes on to the end.
  const words: string[] = []
  const closes = new Map<number, number>()
  const open: number[] = []
  for (const word of text.split(/([(),])/)) {
    if (word === ')') {
      const from = open.pop()
      if (from === undefined) continue
      closes.set(from, words.length)
    } else if (word === '(') open.push(words.length)
    else if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(word)) continue
    words.push(word)
  }

  const moves: Move[] = [START]
  const game = new Chess(fen)
  let on = 0 // the move `game` stands at
  const seek = (id: number) => {
    const ahead: string[] = []
    let to = id
    while (to !== on) {
      if (moves[to].ply > moves[on].ply) {
        ahead.push(moves[to].uci)
        to = moves[to].parent
      } else {
        game.undo()
        on = moves[on].parent
      }
    }
    while (ahead.length) game.move(toMove(ahead.pop()!))
    on = id
  }
  // A line is read to its end before the ones that leave it, so its own moves are the main continuations.
  const todo = [{ from: 0, word: 0 }]
  for (let job = todo.pop(); job; job = todo.pop()) {
    seek(job.from)
    const aside: { from: number; word: number }[] = []
    for (let i = job.word; i < words.length && words[i] !== ')'; i++) {
      if (words[i] === '(') {
        aside.push({ from: on === job.from ? on : moves[on].parent, word: i + 1 })
        i = closes.get(i) ?? words.length
        continue
      }
      const known = follow(moves, on, words[i])
      if (known === undefined && moves.length > MOST) return { tree: { fen, moves, at: 0 }, full: true }
      let san: string
      try {
        san = game.move(toMove(words[i])).san
      } catch {
        break
      }
      on = known ?? add(moves, on, words[i], san)
    }
    // The furthest first, so the board only has to go back; and those from one position in the order they're written.
    todo.push(...aside.sort((a, b) => moves[a.from].ply - moves[b.from].ply || b.word - a.word))
  }
  return { tree: { fen, moves, at: 0 }, full: false }
}

/** A single line of moves, with the last of them on the board. */
export const treeOf = (ucis: string[], fen?: string): Tree => last(readMoves(ucis.join(), fen).tree)

/** Which move is on the board, in words an address can hold: "12" is twelve moves along the main line, "3.1.2" is three
 * along it, then into the first of the other lines there, two moves on. */
export function placeText(t: Tree): string {
  const parts = [0]
  for (const id of pathTo(t)) {
    const which = t.moves[t.moves[id].parent].next.indexOf(id)
    if (which === 0) parts[parts.length - 1]++
    else parts.push(which, 1)
  }
  return parts.join('.')
}
/** The tree with that move on the board, or as near to it as there is. */
export function goToPlace(t: Tree, text: string): Tree {
  const [along, ...turns] = text.split('.').map((n) => Number(n) || 0)
  let at = 0
  const onward = (count: number) => {
    for (let i = 0; i < count && t.moves[at].next.length > 0; i++) at = t.moves[at].next[0]
  }
  onward(along)
  for (let i = 0; i < turns.length; i += 2) {
    const into = t.moves[at].next[turns[i]]
    if (into === undefined) break
    at = into
    onward((turns[i + 1] ?? 1) - 1)
  }
  return goTo(t, at)
}

/* Numbers */

export interface Start {
  move: number
  black: boolean
}
export const startOf = (game: Chess): Start => ({ move: game.moveNumber(), black: game.turn() === 'b' })
export function startOfTree({ fen }: Tree): Start {
  const fields = fen?.split(' ')
  return fields ? { move: Number(fields[5]) || 1, black: fields[1] === 'b' } : { move: 1, black: false }
}
/** The number a move goes by, and whose it is. `ply` counts from 1. */
const numberOf = (ply: number, start: Start) => {
  const whole = ply - 1 + (start.black ? 1 : 0)
  return { move: start.move + Math.floor(whole / 2), black: whole % 2 === 1 }
}

/** Moves on from a position, each with its number where it needs one: ["12. Nf3", "Nc6", "13. Bb5"]. */
export function withNumbers(sans: string[], start: Start): string[] {
  return sans.map((san, i) => {
    const { move, black } = numberOf(i + 1, start)
    return !black ? `${move}. ${san}` : i === 0 ? `${move}… ${san}` : san
  })
}
/** One move with its number: "3… Nc6". */
export const labelOf = (t: Tree, id: number): string => withNumbers([t.moves[id].san], numberOf(t.moves[id].ply, startOfTree(t)))[0]

/** The game as PGN, with every variation in brackets after the move it's instead of. */
export function pgnOfTree(t: Tree): string {
  const start = startOfTree(t)
  const words: string[] = []
  let opened = false
  let numbered = false // the last word was a move, so Black's next one needs no number
  for (const id of walk(t.moves)) {
    if (id === CLOSE) {
      words[words.length - 1] += ')'
      numbered = false
    } else if (id === OPEN) {
      opened = true
      numbered = false
    } else {
      const { move, black } = numberOf(t.moves[id].ply, start)
      const number = !black ? `${move}. ` : numbered ? '' : `${move}... `
      words.push(`${opened ? '(' : ''}${number}${t.moves[id].san}`)
      opened = false
      numbered = true
    }
  }
  const headers = [`[Result "*"]`, ...(t.fen ? ['[SetUp "1"]', `[FEN "${t.fen}"]`] : [])]
  return `${headers.join('\n')}\n\n${[...words, '*'].join(' ')}\n`
}

/* The list of moves */

export interface Cell {
  id: number
  text: string
}
/** One row of the list: a move each of the main line (null for one that's in the row before or after, undefined where
 * there isn't one), or some moves of a variation, `level` deep. */
export type Row =
  | { kind: 'pair'; key: number; number: number; white?: Cell | null; black?: Cell | null }
  | { kind: 'aside'; key: number; level: number; cells: Cell[] }

export function rowsOf(t: Tree): Row[] {
  const start = startOfTree(t)
  const rows: Row[] = []
  let level = 0
  let broken = true // something came between the last move and this one, so it starts a row
  let pair: Extract<Row, { kind: 'pair' }> | null = null
  for (const id of walk(t.moves)) {
    if (id === OPEN || id === CLOSE) {
      level += id === OPEN ? 1 : -1
      broken = true
      continue
    }
    const { san, ply } = t.moves[id]
    const { move, black } = numberOf(ply, start)
    const row = rows.at(-1)
    if (level > 0) {
      const cell = { id, text: !black ? `${move}. ${san}` : broken ? `${move}… ${san}` : san }
      if (!broken && row?.kind === 'aside') row.cells.push(cell)
      else rows.push({ kind: 'aside', key: id, level, cells: [cell] })
    } else if (black && !broken && pair) {
      pair.black = { id, text: san }
    } else {
      if (black && pair) pair.black = null
      pair = { kind: 'pair', key: id, number: move, ...(black ? { white: null, black: { id, text: san } } : { white: { id, text: san } }) }
      rows.push(pair)
    }
    broken = false
  }
  return rows
}
