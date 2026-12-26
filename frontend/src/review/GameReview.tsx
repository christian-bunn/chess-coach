import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Classification, MoveGrade } from '../api'
import { moveLabel, type ReviewSnapshot } from '../board/game'
import { GRADE_META } from '../board/grades'
import type { MoveRef } from '../board/moveRefs'
import { MoveRefText } from '../board/MoveRefText'
import { Button } from '../ui'
import { ChanceGraph } from './ChanceGraph'
import { Moves, StepButtons } from './Moves'
import type { GameReport } from './report'
import {
  REVIEW_GRADES, costliest, countGrades, hadBetter, keyMoments, notBest, sideGrades, withoutAnswer, withoutGrade,
} from './review'
import { Story } from './Story'
import type { Practice } from './useReviewPractice'

interface GameReviewProps {
  review: ReviewSnapshot
  /** What the game says about the student's play: the report, why there isn't one, or null while it's worked out. */
  report: GameReport | string | null
  onRetryReport: () => void
  /** The move on the board (1 = White's first), 0 for the start. */
  at: number
  /** The board shows the engine's better move beside it. */
  withBest: boolean
  onSelect: (ply: number, withBest?: boolean) => void
  /** The same, bringing the board into view if it's been scrolled away. */
  onShow: (ply: number, withBest?: boolean) => void
  practice: Practice | null
  onPractice: (ply: number) => void
  /** What the student can do about the move they're trying again. */
  practiceBox: ReactNode
  /** Show a move mentioned in a comment on the board (null: back to what it showed). */
  onPreview: (move: MoveRef | null) => void
  /** The analysis board, at the position on this one. */
  analyseLink: string
}

/** Beside the board in a review: the story of the game first, then its graph, the moves to try again, and every move. */
export function GameReview({
  review, report, onRetryReport, at, withBest, onSelect, onShow, practice, onPractice, practiceBox, onPreview, analyseLink,
}: GameReviewProps) {
  const every = useMemo(() => keyMoments(review), [review])
  const worst = useMemo(() => costliest(every), [every])
  const [all, setAll] = useState(false)
  // One that's being tried again is always there, even if it isn't one of the few.
  const moments = all || worst.length === 0 ? every : every.filter((g) => worst.includes(g) || g.ply === practice?.ply)

  // Going on to the next one brings it into view.
  const trying = useRef<HTMLLIElement>(null)
  useEffect(() => {
    const panel = trying.current?.closest('.stage-panel')
    if (!trying.current || !panel || panel.scrollHeight <= panel.clientHeight) return
    const [item, box] = [trying.current.getBoundingClientRect(), panel.getBoundingClientRect()]
    if (item.top < box.top || item.bottom > box.bottom) panel.scrollBy({ top: item.top - box.top - 60, behavior: 'smooth' })
  }, [practice?.ply])
  return (
    <div className="rev">
      <Story review={review} report={report} onRetry={onRetryReport} onShow={onShow} />

      <section aria-label="The graph">
        <ChanceGraph review={review} selected={practice?.ply ?? at} onSelect={onSelect} />
        <div className="rev-wide">
          <StepButtons at={at} of={review.plies.length} onStep={onSelect} />
        </div>
        {!practice && <SelectedMove review={review} ply={at} withBest={withBest} onSelect={onSelect} analyseLink={analyseLink} />}
      </section>

      <section aria-label="Key moments">
        <div className="rev-heading">
          <h3>Key moments</h3>
          {worst.length > 1 && !practice && (
            <Button size="small" icon="refresh" onClick={() => onPractice(worst[0].ply)}>Try these {worst.length} again</Button>
          )}
        </div>
        {moments.length === 0 ? (
          <p className="muted">No mistakes worth going back to. Well played!</p>
        ) : (
          <ol className="rev-moments">
            {moments.map((grade) => {
              const practising = practice?.ply === grade.ply
              // The game up to and including the move, which the comment's moves are read against.
              const context = review.plies.slice(0, grade.ply).map((p) => p.uci)
              return (
                <li
                  key={grade.ply} ref={practising ? trying : undefined}
                  className={practising || (!practice && at === grade.ply) ? 'selected' : ''}
                >
                  <button type="button" className="rev-moment" onClick={() => onShow(grade.ply)} title="Show it on the board">
                    <Grade of={grade.classification} />
                    <strong>{moveLabel(grade.ply - 1, grade.san)}</strong>
                    <span className="muted">{GRADE_META[grade.classification].label}</span>
                  </button>
                  {grade.message && (
                    <p>
                      {/* While they're trying again, the comment mustn't give the answer away. */}
                      <MoveRefText
                        text={withoutGrade(practising ? withoutAnswer(grade.message) : grade.message)} context={context}
                        onPreview={onPreview}
                      />
                    </p>
                  )}
                  {practising ? (
                    practiceBox
                  ) : (
                    hadBetter(grade) && (
                      <div className="rev-buttons">
                        <Button size="small" icon="refresh" onClick={() => onPractice(grade.ply)}>Try again</Button>
                        <Button size="small" variant="quiet" icon="eye" onClick={() => onShow(grade.ply, true)}>Best move</Button>
                      </div>
                    )
                  )}
                </li>
              )
            })}
          </ol>
        )}
        {every.length > worst.length && worst.length > 0 && (
          <Button size="small" variant="quiet" onClick={() => setAll(!all)}>
            {all ? 'Only the ones that cost most' : `Show all ${every.length} key moments`}
          </Button>
        )}
      </section>

      <section aria-label="All the moves">
        <h3>All the moves</h3>
        <Moves plies={review.plies} current={at} onSelect={onSelect} />
        <details className="rev-counts">
          <summary>How the moves were graded</summary>
          <Counts review={review} />
        </details>
      </section>
    </div>
  )
}

function Grade({ of }: { of: Classification }) {
  return <span className="badge small" style={{ background: GRADE_META[of].color }}>{GRADE_META[of].symbol}</span>
}

function Counts({ review }: { review: ReviewSnapshot }) {
  const [mine, theirs] = [true, false].map((side) => countGrades(sideGrades(review, side)))
  return (
    <table>
      <thead>
        <tr><th /><th>You</th><th>Opponent</th></tr>
      </thead>
      <tbody>
        {REVIEW_GRADES.map((c) => (
          <tr key={c}>
            <th><Grade of={c} />{GRADE_META[c].label}</th>
            <td>{mine[c]}</td>
            <td>{theirs[c]}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The move on the board: whose it was, its grade, and the engine's move when it would have played another. */
function SelectedMove({ review, ply, withBest, onSelect, analyseLink }: {
  review: ReviewSnapshot
  ply: number
  withBest: boolean
  onSelect: GameReviewProps['onSelect']
  analyseLink: string
}) {
  const played = review.plies[ply - 1]
  const grade: MoveGrade | null = played?.grade ?? null
  const another = grade !== null && notBest(grade)
  let what: ReactNode = 'The starting position.'
  if (played) {
    what = (
      <>
        {grade && <Grade of={grade.classification} />}
        <strong>{moveLabel(ply - 1, played.san)}</strong>
        {grade && (
          <span className="muted">
            {grade.color === review.userColor ? 'by you' : 'by your opponent'}
            {another ? `. Best was ${grade.best_san}` : grade.classification === 'forced' ? '. The only move' : ". The engine's move too"}
          </span>
        )}
      </>
    )
  }
  return (
    <div className="rev-selected">
      <p>{what}</p>
      <div className="rev-buttons">
        <Button size="small" icon="eye" aria-pressed={withBest} disabled={!another} onClick={() => onSelect(ply, !withBest)}>
          {withBest ? 'Hide best move' : 'Best move'}
        </Button>
        <Button size="small" variant="quiet" icon="search" to={analyseLink}>Analyse from here</Button>
      </div>
    </div>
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
    right: `${attempt && attempt.classification !== 'good' ? 'Yes! ' : ''}${attempt?.message ?? ''}`,
    // An inaccuracy's comment ends by naming the better move, which would give the answer away.
    wrong: withoutAnswer(attempt?.message ?? (attempt ? GRADE_META[attempt.classification].label : '')),
    shown: `The best move was ${original.grade?.best_san}. It's drawn on the board.`,
    error: "The engine isn't answering. Try that move again.",
  }[status]
  const finished = status === 'right' || status === 'shown'
  return (
    <div className={`rev-practice ${status}`} role="status">
      <p><MoveRefText text={text} context={tried} onPreview={onPreview} /></p>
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
