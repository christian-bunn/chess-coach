import type { Classification, MoveGrade } from '../api'
import { GOOD_GRADES, GRADE_META } from '../board/grades'
import type { BoardPreview } from '../board/moveRefs'
import type { Chess } from 'chess.js'
import { buildGame, gameFrom, moveLabel, type ReviewSnapshot } from '../board/game'

/** The grades the review counts, best first. */
export const REVIEW_GRADES: Classification[] = [
  'great', 'best', 'excellent', 'good', 'book', 'inaccuracy', 'mistake', 'miss', 'blunder',
]

/** The opening the game reached (its deepest named position), e.g. { name: "Italian Game", eco: "C50" }. */
export function openingOf(plies: { grade: MoveGrade | null }[]): { name: string; eco: string | null } | null {
  const grade = plies.findLast((p) => p.grade?.opening)?.grade
  return grade?.opening ? { name: grade.opening, eco: grade.eco } : null
}

// The student's moves worth going back to (plus any move that missed a mate). Inaccuracies too, to see what was
// better.
const KEY_GRADES: ReadonlySet<Classification> = new Set(['great', 'inaccuracy', 'mistake', 'miss', 'blunder'])

/** How accurately one move was played, 0-100, from how much of the mover's winning chance it gave away (Lichess's formula). */
export function moveAccuracy(winLoss: number): number {
  return Math.min(100, Math.max(0, 103.1668 * Math.exp(-0.04354 * winLoss) - 3.1669))
}

/**
 * Accuracy over a game: the average of the plain mean and the harmonic mean of the moves' accuracies, so a
 * few bad moves weigh more than in a plain average (Lichess does something similar). Forced moves don't count.
 */
export function accuracy(grades: MoveGrade[]): number | null {
  const scores = grades.filter((g) => g.classification !== 'forced').map((g) => moveAccuracy(g.win_loss))
  if (scores.length === 0) return null
  const mean = scores.reduce((a, b) => a + b, 0) / scores.length
  const harmonic = scores.length / scores.reduce((a, b) => a + 1 / Math.max(b, 1), 0)
  return (mean + harmonic) / 2
}

/** The grades of the student's moves (`mine`) or the opponent's: the ones played in this game, or with `given` the
 * ones that were on the board when it began as well (useLead.ts), which have their marks but weren't anyone's
 * choice here. */
export function sideGrades(review: ReviewSnapshot, mine: boolean, given = false): MoveGrade[] {
  return review.plies.flatMap((p) => (p.grade && (given || !p.given) && (p.grade.color === review.userColor) === mine ? [p.grade] : []))
}

export function countGrades(grades: MoveGrade[]): Record<Classification, number> {
  const counts = Object.fromEntries(Object.keys(GRADE_META).map((c) => [c, 0])) as Record<Classification, number>
  for (const g of grades) counts[g.classification]++
  return counts
}

/** The student's moves worth looking at again: great moves, inaccuracies, mistakes, misses, blunders and missed
 * mates. */
export function keyMoments(review: ReviewSnapshot): MoveGrade[] {
  return sideGrades(review, true).filter((g) => KEY_GRADES.has(g.classification) || g.missed_mate_in !== null)
}

/** The few of those that cost the most, in the order they were played: what to go back to first. */
export function costliest(moments: MoveGrade[], limit = 5): MoveGrade[] {
  const cost = (g: MoveGrade) => g.win_loss + (g.missed_mate_in !== null && g.missed_mate_in <= 3 ? 15 : 0)
  return moments.filter(hadBetter).sort((a, b) => cost(b) - cost(a)).slice(0, limit).sort((a, b) => a.ply - b.ply)
}

/** The student's inaccuracies, mistakes, misses and blunders, and any mate they missed: what "next mistake" goes to. */
export function mistakes(review: ReviewSnapshot): MoveGrade[] {
  return keyMoments(review).filter((g) => g.classification !== 'great')
}

/** A comment without its first words, where they're only the grade and whose it is ("Mistake. ...", "Blunder by your
 * opponent! ..."), which are shown already. */
export function withoutGrade(message: string): string {
  return message.replace(/^(Inaccuracy|Mistake|Blunder)( by your opponent)?[.!] (?=\S)/, '')
}

/**
 * What the coach says of a move once the game is over: the better move by name and what it would have done, with
 * nothing left to find (the server's `looking_back`). Null when there's nothing to add to the grade. A grade from
 * before there was such a thing only has the comment made as the move was played.
 */
export function lookingBack(grade: MoveGrade): string | null {
  if (grade.looking_back !== undefined) return grade.looking_back
  return grade.message ? withoutGrade(grade.message) : null
}

const WORTH: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 }

/** How much more material `side` has than the other on `game`'s board, in pawns. */
function ahead(game: Chess, side: 'w' | 'b'): number {
  let sum = 0
  for (const piece of game.board().flat()) if (piece) sum += (piece.color === side ? 1 : -1) * WORTH[piece.type]
  return sum
}

/** How far along a line material is counted, in moves by either side: as far as the server looks (MATERIAL_HORIZON). */
const HORIZON = 6

/**
 * As much of one of the engine's lines (SAN) as says what its first move does: that move, the reply and the move
 * after, or on to the move that wins the most there is to win in its first six. The whole line is eight moves, which
 * is a lot to read off a card. `before`: the game's moves (UCI) up to the position the line starts from.
 */
export function shortLine(line: string[], before: string[], fen?: string | null): string[] {
  if (line.length <= 3) return line
  try {
    const game = gameFrom(before, fen)
    const side = game.turn()
    const start = ahead(game, side)
    const balance = line.slice(0, HORIZON).map((san) => {
      game.move(san)
      return ahead(game, side)
    })
    const most = Math.max(...balance)
    return line.slice(0, most > start ? Math.max(3, balance.indexOf(most) + 1) : 3)
  } catch {
    return line.slice(0, 3)
  }
}

/** "12.Nf3 12...Nc6 13.d4": a line in SAN from the 0-based ply `from` of a game (that began at `fen`). Every move has its number, so that each can be
 * pointed at to see it on the board (moveRefs.ts). */
export function numberedLine(line: string[], from: number, fen?: string | null): string {
  return line.map((san, i) => moveLabel(from + i, san, fen).replace(' ', '')).join(' ')
}

/** A comment without the sentence naming the better move ("3.d4 was better.", "3.d4 was a little stronger."), which
 * would give the answer away while retrying. */
export function withoutAnswer(message: string): string {
  return message.replace(/ \S+ was (better|a little stronger)\.$/, '')
}

/** Whether the engine had a clearly better move than `grade`'s. */
export function hadBetter(grade: MoveGrade): boolean {
  return !GOOD_GRADES.has(grade.classification) && grade.classification !== 'forced' && !!grade.best_move && grade.best_move !== grade.uci
}

/** Whether the engine would have played something else (its move can then be shown, whatever the grade). */
export function notBest(grade: MoveGrade): boolean {
  return grade.classification !== 'forced' && !!grade.best_move && grade.best_move !== grade.uci
}

/** Whether a move was one of the student's own that gave something away: an inaccuracy, a mistake or a blunder made
 * in this game. (A miss gave nothing away: it let something go.) */
export function gaveAway(review: ReviewSnapshot, ply: number): boolean {
  const played = review.plies[ply - 1]
  const grade = played?.grade
  return !!grade && !played.given && grade.color === review.userColor && hadBetter(grade) && grade.classification !== 'miss'
}

/** The squares of a move given in SAN on `position`, if it can be played there. */
function squares(position: Chess, san: string | undefined): { from: string; to: string } | undefined {
  if (!san) return undefined
  try {
    const { from, to } = gameFrom([], position.fen()).move(san)
    return { from, to }
  } catch {
    return undefined
  }
}

/**
 * The board for move `ply` (1 = White's first) of the reviewed game: the position after it, with its grade on
 * the piece that moved. A move that was graded down has the engine's better one drawn as an arrow, from where its
 * piece stood before, and one of the student's that gave something away has the reply that shows it drawn too, as
 * the threat it is.
 */
export function previewMove(review: ReviewSnapshot, ply: number): BoardPreview {
  const played = review.plies[ply - 1]
  const grade = played.grade
  const best = grade && hadBetter(grade) ? grade : null
  const after = buildGame(review.plies.slice(0, ply), review.fen)
  return {
    fen: after.fen(),
    from: played.uci.slice(0, 2),
    to: played.uci.slice(2, 4),
    played: true,
    badge: grade?.classification,
    label:
      moveLabel(ply - 1, played.san, review.fen) +
      (grade ? ` · ${GRADE_META[grade.classification].label}` : '') +
      (best ? ` · best was ${best.best_san}` : ''),
    best: best?.best_move ? { from: best.best_move.slice(0, 2), to: best.best_move.slice(2, 4) } : undefined,
    reply: grade && gaveAway(review, ply) ? squares(after, grade.refutation[0]) : undefined,
  }
}

/**
 * The board with the engine's move played in place of move `ply`: the position it would have led to, with the mark
 * of a best move on the piece. Null where the engine would have played the same, or the move can't be made.
 */
export function previewBest(review: ReviewSnapshot, ply: number): BoardPreview | null {
  const grade = review.plies[ply - 1]?.grade
  if (!grade?.best_move || !notBest(grade)) return null
  try {
    const before = review.plies.slice(0, ply - 1).map((p) => p.uci)
    return {
      fen: gameFrom([...before, grade.best_move], review.fen).fen(),
      from: grade.best_move.slice(0, 2),
      to: grade.best_move.slice(2, 4),
      played: true,
      badge: 'best',
      label: `${moveLabel(ply - 1, grade.best_san ?? '', review.fen)} · ${GRADE_META.best.label}`,
    }
  } catch {
    return null
  }
}

/** The student's winning chances (0-100) after each ply, starting from the initial position. */
export function winningChances(review: ReviewSnapshot): number[] {
  const chances: number[] = []
  let last = 50
  for (let i = 0; i <= review.plies.length; i++) {
    const ev = review.evals[i]
    if (ev) last = review.userColor === 'white' ? ev.white_win : 100 - ev.white_win
    chances.push(last)
  }
  return chances
}

/** What a PGN of the game can say with nothing but the review to go on. */
export function headersOf(review: ReviewSnapshot): Record<string, string | undefined> {
  const mine = review.userColor === 'white'
  const end = gameFrom(review.plies.map((p) => p.uci), review.fen)
  return {
    White: mine ? 'You' : 'Opponent',
    Black: mine ? 'Opponent' : 'You',
    Result: end.isCheckmate() ? (end.turn() === 'w' ? '0-1' : '1-0') : end.isDraw() ? '1/2-1/2' : undefined,
  }
}
