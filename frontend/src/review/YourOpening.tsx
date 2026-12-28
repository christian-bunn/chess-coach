import { useEffect, useMemo, useState } from 'react'
import { SAVED, type MoveGrade } from '../api'
import type { ReviewSnapshot } from '../board/game'
import type { MoveRef } from '../board/moveRefs'
import { MoveRefText } from '../board/MoveRefText'
import { check, type Parting } from '../features/courses/api'
import { count, label, runAddress } from '../features/courses/lines'
import { Button } from '../ui'
import { hadBetter, notBest } from './review'

interface YourOpeningProps {
  review: ReviewSnapshot
  /** The move being tried again (1 = White's first), whose answer mustn't be given away; null if there's none. */
  trying: number | null
  onPreview: (move: MoveRef | null) => void
}

/** Where the game left the student's opening courses, and what to practise about it. Nothing if it never entered one. */
export function YourOpening({ review, trying, onPreview }: YourOpeningProps) {
  const [found, setFound] = useState<Awaited<ReturnType<typeof check>> | null>(null)
  // By what the moves are, not by the review they're in: it's handed over anew as its first moves get their marks
  // (useLead.ts), and the question is the same one.
  const played = review.plies.map((p) => p.uci).join(' ')
  const moves = useMemo(() => (played ? played.split(' ') : []), [played])
  useEffect(() => {
    setFound(null)
    if (review.fen) return // the courses all begin from the normal start
    const controller = new AbortController()
    // It's an extra: if it can't be had, the review does without.
    const ask = () => void check(moves, review.userColor, controller.signal).then(setFound, () => {})
    ask()
    // Straight after a game, the review can be open before the game is kept, which is what brings a line back.
    window.addEventListener(SAVED, ask)
    return () => {
      controller.abort()
      window.removeEventListener(SAVED, ask)
    }
  }, [moves, review.fen, review.userColor])

  const parting = found?.parting
  if (!parting || !wasPlayed(review, parting)) return null
  const { who, ply, lines } = parting
  const line = lines[0]
  const answers = who === 'you' ? ply + 1 : ply + 2 // the move that what's said here would give away
  const hidden = trying === answers
  const move = parting.expected[0]
  const text = (words: string) => <MoveRefText text={words} context={moves} onPreview={onPreview} />
  return (
    <section aria-label="Your opening">
      <h3>Your opening</h3>
      <p>
        <Followed parting={parting} over={review.result !== null} />
        {who === 'you' && <> {text(youLeft(parting, review.plies[ply].san, hidden))}</>}
        {who === 'opponent' && <> {text(theyLeft(parting, review.plies[ply].san))}</>}
        {parting.reordered && ' The moves came in a different order from the course.'}
      </p>
      {who === 'you' && !hidden && move.why && <p>{text(move.why)}</p>}
      {who === 'opponent' && !hidden && review.plies[ply + 1]?.grade && <p>{text(answered(ply + 1, review.plies[ply + 1].grade!))}</p>}
      {(who === 'you' || (who === 'whole' && !line.learned)) && (
        <>
          <p className="muted">
            {line.learned
              ? `The line to practise is “${line.title}”.`
              : who === 'you' ? `“${line.title}” is a line you haven't learned yet.` : "You haven't learned this line yet."}
            {found.back && ` ${comesBack(found.back)}`}
          </p>
          <div className="rev-buttons">
            <Button size="small" icon="target" to={runAddress(line.course, line.line, line.learned ? 'review' : 'learn')}>Practise this line</Button>
          </div>
        </>
      )}
    </section>
  )
}

/** How far the game went with the course, by the course's name. (Names aren't searched for moves: "1...e5 for Black".) */
function Followed({ parting: { who, followed, begun, lines }, over }: { parting: Parting; over: boolean }) {
  const names = [...new Set(lines.map((l) => l.name))]
  const course = `${begun ? 'your' : 'the'} ${listed(names)} course${names.length === 1 ? '' : 's'}`
  if (who === 'whole') return `You played the whole of “${lines[0].title}” from ${course}, all ${followed} moves of it.`
  if (who === 'ended') {
    return over ? `You were still in ${course} when the game ended, after ${count(followed, 'move')}.` : `You've followed ${course} for ${count(followed, 'move')} so far.`
  }
  return `You followed ${course} for ${count(followed, 'move')}.`
}

function youLeft({ ply, expected }: Parting, san: string, hidden: boolean): string {
  const at = Math.floor(ply / 2) + 1
  const played = `At move ${at} you played ${label(ply, san)}`
  if (hidden) return `${played}, which isn't the course's move.`
  return `${played}. The course plays ${listed(expected.map((m) => label(ply, m.san)), 'or')} there.`
}

function theyLeft({ ply, expected, lines }: Parting, san: string): string {
  const one = new Set(lines.map((l) => l.course)).size === 1
  return `Your opponent left at move ${Math.floor(ply / 2) + 1} with ${label(ply, san)}, a move ${one ? "it doesn't" : "they don't"} cover. ` +
    `${one ? 'It covers' : 'They cover'} ${listed(expected.map((m) => label(ply, m.san)))} there.`
}

/** The student's first move after the opponent left (at 0-based `index`), and the engine's opinion of it. */
function answered(index: number, grade: MoveGrade): string {
  const played = `You answered ${label(index, grade.san)}`
  if (grade.classification === 'forced') return `${played}, the only move.`
  if (!notBest(grade)) return `${played}, the engine's choice too.`
  const best = label(index, grade.best_san!)
  return hadBetter(grade) ? `${played}. The engine preferred ${best}.` : `${played}, which was fine. The engine's first choice was ${best}.`
}

/** A game played on from a position starts with moves that were there already, which nobody graded. If the game was
 * out of the course by the time it began, or the whole line was given, there's nothing to say. */
function wasPlayed({ plies }: ReviewSnapshot, { who, ply }: Parting): boolean {
  const last = who === 'you' || who === 'opponent' ? ply : ply - 1
  return !plies.some((p) => p.grade) || plies.slice(0, last + 1).some((p) => p.grade)
}

function comesBack(due: string): string {
  const day = new Date(due)
  if (day.getTime() <= Date.now()) return "It's due now."
  return day.toDateString() === new Date().toDateString() ? 'It comes back later today.' : 'It comes back tomorrow.'
}

const listed = (things: string[], word = 'and') =>
  things.length < 2 ? things.join('') : `${things.slice(0, -1).join(', ')} ${word} ${things[things.length - 1]}`
