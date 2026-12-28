import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Classification, MoveGrade } from '../api'
import { gameFrom, moveLabel, type ReviewSnapshot } from '../board/game'
import { GRADE_META, formatEval } from '../board/grades'
import { analyseAddress } from '../board/links'
import type { MoveRef } from '../board/moveRefs'
import { MoveRefText } from '../board/MoveRefText'
import { useApp } from '../state'
import { Button } from '../ui'
import { hadBetter, lookingBack, notBest, numberedLine, shortLine, withoutAnswer, withoutGrade } from './review'
import type { Practice } from './useReviewPractice'

/** A grade's mark: the same one the board puts on the piece. */
export function Grade({ of, big = false }: { of: Classification; big?: boolean }) {
  return <span className={big ? 'badge' : 'badge small'} style={{ background: GRADE_META[of].color }}>{GRADE_META[of].symbol}</span>
}

/** What a move was, said after its name: "12.Qc1 is a miss". */
const IS: Record<Classification, string> = {
  great: 'is a great move',
  best: 'is the best move',
  excellent: 'is excellent',
  good: 'is good',
  book: 'is a book move',
  forced: 'is forced',
  inaccuracy: 'is an inaccuracy',
  mistake: 'is a mistake',
  miss: 'is a miss',
  blunder: 'is a blunder',
}

/** What there is to say of a move the coach left without a comment: only what its grade says already. */
function plainly(grade: MoveGrade): string {
  if (grade.classification === 'forced') return 'It was the only legal move.'
  if (grade.classification === 'book') return `Opening theory${grade.opening ? `: the ${grade.opening}` : ''}.`
  return notBest(grade) ? `The engine preferred ${grade.best_san}.` : 'The engine would play it too.'
}

interface CoachProps {
  review: ReviewSnapshot
  /** The move on the board (1 = White's first), 0 for the start. */
  ply: number
  /** The board shows the engine's move, played in place of this one. */
  withBest: boolean
  onBest: (on: boolean) => void
  /** Show a move mentioned in a comment on the board (null: back to what it showed). */
  onPreview: (move: MoveRef | null) => void
  onStep: (ply: number) => void
  /** The move being tried again, and what the student can do about it. */
  practice: Practice | null
  practiceBox: ReactNode
  onPractice: (ply: number) => void
  onSummary: () => void
  /** The analysis board, at the position on this one. */
  analyseLink: string
  /** Where to come back to from a game played on from here. */
  playBack: string
}

/**
 * The coach on the move that's on the board: what it was ("12.Qc1 is a miss"), a sentence or two on why, the start
 * of the engine's line where it had a better move, and what to do next. The engine's lines in full are with the other
 * things to do with the position, for whoever wants them. While a move is being tried again, it's that move and how
 * the try went.
 */
export function Coach({
  review, ply, withBest, onBest, onPreview, onStep, practice, practiceBox, onPractice, onSummary, analyseLink, playBack,
}: CoachProps) {
  const { playFrom } = useApp()
  // The other things to do with the position, out of the way until they're wanted.
  const [more, setMore] = useState(false)
  // Brought into view when they open: in a short window they may be below what the coach says.
  const extras = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (more) extras.current?.scrollIntoView({ block: 'nearest' })
  }, [more])
  const shown = practice?.ply ?? ply
  const played = review.plies[shown - 1]
  const grade: MoveGrade | null = played?.grade ?? null
  const context = useMemo(() => review.plies.slice(0, shown).map((p) => p.uci), [review, shown])
  const over = useMemo(() => gameFrom(context, review.fen).isGameOver(), [context, review.fen])
  const name = played && moveLabel(shown - 1, played.san, review.fen).replace(' ', '')
  // With the engine's move on the board in place of the one played, it's that move the card is about.
  const instead = !practice && withBest && grade?.best_san ? moveLabel(shown - 1, grade.best_san, review.fen).replace(' ', '') : null
  // The engine's move keeps what there was before the move, which is how the position before it is valued.
  const evaluation = review.evals[instead ? shown - 1 : shown]
  const head = played && (
    <header>
      {grade && <Grade of={instead ? 'best' : grade.classification} big />}
      <div className="rev-coach-what">
        <span>
          <strong>{instead ?? name}</strong>
          {grade && ` ${IS[instead ? 'best' : grade.classification]}`}
        </span>
        {grade && (
          <span className="muted">
            {instead ? `in place of ${name}` : played.given ? 'before the game began' : grade.color === review.userColor ? 'by you' : 'by your opponent'}
          </span>
        )}
      </div>
      {!practice && evaluation && <span className="rev-eval" title="The engine's evaluation after this move, from White's side">{formatEval(evaluation)}</span>}
      {!practice && (
        <Button
          size="small" variant="quiet" icon="more" aria-expanded={more} aria-label="More to do with this position" onClick={() => setMore(!more)}
          title="More: the engine's lines, analyse from here, ask why not another move, or play on from here"
        />
      )}
    </header>
  )
  if (practice) {
    return (
      <article className="rev-coach">
        {head}
        {/* While they're trying again, the comment mustn't give the answer away. */}
        {grade?.message && (
          <div className="rev-coach-says">
            <p><MoveRefText text={withoutGrade(withoutAnswer(grade.message))} context={context} fen={review.fen} onPreview={onPreview} /></p>
          </div>
        )}
        {practiceBox}
      </article>
    )
  }
  if (!played) {
    return (
      <article className="rev-coach">
        <p>{review.fen ? 'The position it began from.' : 'The starting position.'}</p>
        <div className="rev-buttons">
          {review.plies.length > 0 && <Button size="small" variant="primary" icon="forward" onClick={() => onStep(1)}>First move</Button>}
        </div>
      </article>
    )
  }
  const another = grade !== null && notBest(grade)
  // A move that was there when the game began wasn't a choice made in it, so there's nothing to try again.
  const mine = grade?.color === review.userColor && !played.given
  const better = grade !== null && hadBetter(grade)
  const said = grade && (lookingBack(grade) ?? plainly(grade))
  // How it works, for a move of the student's: the first few moves of the better one, or of their own where the
  // coach says it wins something. Of their opponent's moves the arrow on the board is enough.
  const shows = mine && grade.best_line.length > 1 && (better || said?.startsWith('It wins '))
  const how = shows ? shortLine(grade.best_line, context.slice(0, -1), review.fen) : []
  // The engine's lines in full, for whoever asks. Only a move that was graded down had a better one; otherwise it's
  // just what the engine would have played.
  const lines = grade
    ? [
        { label: better ? 'Better' : "The engine's line", moves: another ? grade.best_line : [], from: shown - 1 },
        { label: better ? 'What it allowed' : 'The engine expects', moves: grade.refutation, from: shown },
      ].filter((line) => line.moves?.length)
    : []
  return (
    <article className="rev-coach">
      {head}
      {/* What's said scrolls if it's long; the buttons under it stay where they are. */}
      <div className="rev-coach-says">
        {grade && (
          <p><MoveRefText text={said ?? ''} context={context} fen={review.fen} onPreview={onPreview} /></p>
        )}
        {/* A move that was on the board when the game began, before its turn has come (useLead.ts). */}
        {!grade && <p className="muted">The coach hasn't looked at this move yet.</p>}
        {how.length > 0 && (
          <p className="rev-line">
            <span className="muted">{better ? 'Best line' : 'The line'}:</span> <MoveRefText line text={numberedLine(how, shown - 1, review.fen)} context={context} fen={review.fen} onPreview={onPreview} />
          </p>
        )}
        {more && lines.map(({ label, moves, from }) => (
          <p key={label} className="rev-line">
            <span className="muted">{label}:</span> <MoveRefText line text={numberedLine(moves, from, review.fen)} context={context} fen={review.fen} onPreview={onPreview} />
          </p>
        ))}
        {more && (
          <div className="rev-more" ref={extras}>
            <Button size="small" variant="quiet" icon="search" to={analyseLink}>Analyse from here</Button>
            {!over && (
              <Button
                size="small" variant="quiet" icon="pawn"
                onClick={() => playFrom({ fen: review.fen, moves: context, side: review.userColor, name: 'position in your game', back: playBack })}
              >
                Play from here
              </Button>
            )}
            <Button
              size="small" variant="quiet" icon="bulb" title="Try another move in place of this one, and hear what the engine makes of it"
              to={`${analyseAddress({ fen: review.fen ?? undefined, moves: review.plies.map((p) => p.uci), at: Math.max(0, shown - 1), side: review.userColor })}&ask=1`}
            >
              Why not another move?
            </Button>
          </div>
        )}
      </div>
      <div className="rev-buttons">
        {mine && better && <Button size="small" icon="refresh" onClick={() => onPractice(shown)}>Try again</Button>}
        <Button
          size="small" icon="eye" aria-pressed={withBest} disabled={!another && !withBest} onClick={() => onBest(!withBest)}
          title={withBest ? 'Back to the move that was played (B)' : 'Play the best move on the board in its place (B)'}
        >
          Best move
        </Button>
        {shown < review.plies.length
          ? <Button size="small" variant="primary" icon="forward" onClick={() => onStep(shown + 1)}>Next</Button>
          : <Button size="small" variant="primary" onClick={onSummary}>Back to the summary</Button>}
      </div>
    </article>
  )
}

/** Trying a move again: what to do, how the try went, and what's next. */
export function PracticeBox({ practice, review, onPreview, onTryAgain, onShowBest, onStop, onNext }: {
  practice: Practice
  review: ReviewSnapshot
  onPreview: (move: MoveRef | null) => void
  onTryAgain: () => void
  onShowBest: () => void
  onStop: () => void
  /** On to the next one, if there is one. */
  onNext: (() => void) | null
}) {
  const { ply, status, attempt } = practice
  const original = review.plies[ply - 1]
  // The comment on a try is about the game with that move played instead.
  const tried = useMemo(
    () => (attempt ? [...review.plies.slice(0, ply - 1).map((p) => p.uci), attempt.uci] : undefined),
    [review, ply, attempt],
  )
  const text = {
    thinking: `You played ${original.san} here. Find something better on the board.`,
    grading: 'Checking your move…',
    right: `${attempt && attempt.classification !== 'good' ? 'Yes. ' : ''}${attempt?.message ?? ''}`,
    // An inaccuracy's comment ends by naming the better move, which would give the answer away.
    wrong: withoutAnswer(attempt?.message ?? (attempt ? GRADE_META[attempt.classification].label : '')),
    shown: `The best move was ${original.grade?.best_san}. It's drawn on the board.`,
    error: "The engine isn't answering. Try that move again.",
  }[status]
  const finished = status === 'right' || status === 'shown'
  return (
    <div className={`rev-practice ${status}`} role="status">
      <p><MoveRefText text={text} context={tried} fen={review.fen} onPreview={onPreview} /></p>
      <div className="rev-buttons">
        {finished && onNext && <Button size="small" variant="primary" icon="forward" onClick={onNext}>Next one</Button>}
        {(status === 'wrong' || status === 'error') && <Button size="small" variant="primary" icon="refresh" onClick={onTryAgain}>Try again</Button>}
        {status === 'shown' && <Button size="small" icon="refresh" onClick={onTryAgain}>Play it yourself</Button>}
        {(status === 'thinking' || status === 'wrong') && <Button size="small" icon="eye" onClick={onShowBest}>Best move</Button>}
        <Button size="small" variant="quiet" onClick={onStop}>{finished ? 'Done' : 'Stop'}</Button>
      </div>
    </div>
  )
}
