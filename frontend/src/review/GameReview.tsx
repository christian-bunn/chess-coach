import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Classification, MoveGrade } from '../api'
import { gameFrom, moveLabel, startOf, type ReviewSnapshot } from '../board/game'
import { GRADE_META } from '../board/grades'
import { analyseAddress } from '../board/links'
import type { MoveRef } from '../board/moveRefs'
import { MoveRefText } from '../board/MoveRefText'
import { useApp } from '../state'
import { Button } from '../ui'
import { ChanceGraph } from './ChanceGraph'
import { Export, type ExportProps } from './Export'
import { Moves } from './Moves'
import type { GameReport } from './report'
import {
  REVIEW_GRADES, costliest, countGrades, hadBetter, keyMoments, notBest, numberedLine, sideGrades, withoutAnswer, withoutGrade,
} from './review'
import { Story } from './Story'
import { YourOpening } from './YourOpening'
import type { Practice } from './useReviewPractice'

interface GameReviewProps {
  review: ReviewSnapshot
  /** What the game says about the student's play: the report, why there isn't one, or null while it's worked out. */
  report: GameReport | string | null
  onRetryReport: () => void
  /** The move on the board (1 = White's first), 0 for the start. */
  at: number
  /** How many of the game's moves are on the board: one fewer when that move is compared with a better one. */
  here: number
  /** The buttons that step through the game. */
  steps: ReactNode
  /** The board shows the engine's better move beside it. */
  withBest: boolean
  onBest: (on: boolean) => void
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
  /** Where to come back to from a game played on from here. */
  playBack: string
  headers?: ExportProps['headers']
  link?: ExportProps['link']
}

/** Beside the board in a review: the story of the game first, then its graph, the moves to try again, and every move. */
export function GameReview({
  review, report, onRetryReport, at, here, steps, withBest, onBest, onSelect, onShow, practice, onPractice, practiceBox, onPreview,
  analyseLink, playBack, headers, link,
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
      <YourOpening review={review} trying={practice?.ply ?? null} onPreview={onPreview} />

      <section aria-label="The graph">
        <ChanceGraph review={review} selected={practice?.ply ?? at} onSelect={onSelect} />
        <div className="rev-wide">{steps}</div>
        {!practice && (
          <SelectedMove
            review={review} ply={at} here={here} withBest={withBest} onBest={onBest} onPreview={onPreview} analyseLink={analyseLink}
            playBack={playBack}
          />
        )}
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
                    <strong>{moveLabel(grade.ply - 1, grade.san, review.fen)}</strong>
                    <span className="muted">{GRADE_META[grade.classification].label}</span>
                  </button>
                  {grade.message && (
                    <p>
                      {/* While they're trying again, the comment mustn't give the answer away. */}
                      <MoveRefText
                        text={withoutGrade(practising ? withoutAnswer(grade.message) : grade.message)} context={context} fen={review.fen}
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
        <Moves plies={review.plies} current={at} onSelect={onSelect} start={startOf(review.fen)} />
        <details className="rev-counts">
          <summary>How the moves were graded</summary>
          <Counts review={review} />
        </details>
      </section>

      <Export review={review} at={here} headers={headers} link={link} />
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

/** The move on the board: whose it was, its grade, what the coach says about it, and the engine's line when it would
 * have played another. */
function SelectedMove({ review, ply, here, withBest, onBest, onPreview, analyseLink, playBack }: {
  review: ReviewSnapshot
  ply: number
} & Pick<GameReviewProps, 'here' | 'withBest' | 'onBest' | 'onPreview' | 'analyseLink' | 'playBack'>) {
  const { playFrom } = useApp()
  const played = review.plies[ply - 1]
  const grade: MoveGrade | null = played?.grade ?? null
  const another = grade !== null && notBest(grade)
  const context = useMemo(() => review.plies.slice(0, ply).map((p) => p.uci), [review, ply])
  const position = useMemo(() => review.plies.slice(0, here).map((p) => p.uci), [review, here])
  const over = useMemo(() => gameFrom(position, review.fen).isGameOver(), [position, review.fen])
  // Only a move that cost something had a better one; otherwise it's just what the engine would have played.
  const lines = grade
    ? [
        { label: grade.win_loss > 0 ? 'Better' : "The engine's line", moves: another ? grade.best_line : [], from: ply - 1 },
        { label: hadBetter(grade) ? 'What it allowed' : 'The engine expects', moves: grade.refutation, from: ply },
      ].filter((line) => line.moves?.length)
    : []
  let what: ReactNode = review.fen ? 'The position it began from.' : 'The starting position.'
  if (played) {
    what = (
      <>
        {grade && <Grade of={grade.classification} />}
        <strong>{moveLabel(ply - 1, played.san, review.fen)}</strong>
        {grade && (
          <span className="muted">
            {grade.color === review.userColor ? 'by you' : 'by your opponent'}
            {another ? (grade.best_line?.length ? '' : `. Best was ${grade.best_san}`) : grade.classification === 'forced' ? '. The only move' : ". The engine's move too"}
          </span>
        )}
      </>
    )
  }
  return (
    <div className="rev-selected">
      <p className="rev-what">{what}</p>
      {grade?.message && <p><MoveRefText text={withoutGrade(grade.message)} context={context} fen={review.fen} onPreview={onPreview} /></p>}
      {lines.map(({ label, moves, from }) => (
        <p key={label} className="rev-line">
          <span className="muted">{label}:</span> <MoveRefText text={numberedLine(moves, from, review.fen)} context={context} fen={review.fen} onPreview={onPreview} />
        </p>
      ))}
      <div className="rev-buttons">
        <Button
          size="small" icon="eye" aria-pressed={withBest} disabled={!another && !withBest} onClick={() => onBest(!withBest)}
          title={withBest ? undefined : 'Draw the best move on the board. It stays on as you step through the game.'}
        >
          {withBest ? 'Hide best move' : 'Best move'}
        </Button>
        <Button size="small" variant="quiet" icon="search" to={analyseLink}>Analyse from here</Button>
        <Button
          size="small" variant="quiet" icon="bulb" title="Try another move in place of this one, and hear what the engine makes of it"
          to={`${analyseAddress({ fen: review.fen ?? undefined, moves: review.plies.map((p) => p.uci), at: Math.max(0, ply - 1), side: review.userColor })}&ask=1`}
        >
          Why not another move?
        </Button>
        {!over && (
          <Button
            size="small" variant="quiet" icon="pawn"
            onClick={() => playFrom({ fen: review.fen, moves: position, side: review.userColor, name: 'position in your game', back: playBack })}
          >
            Play from here
          </Button>
        )}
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
