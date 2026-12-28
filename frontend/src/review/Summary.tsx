import { useMemo, useState } from 'react'
import type { Classification, MoveGrade } from '../api'
import { moveLabel, type ReviewSnapshot } from '../board/game'
import { GRADE_META } from '../board/grades'
import type { MoveRef } from '../board/moveRefs'
import { MoveRefText } from '../board/MoveRefText'
import { Button } from '../ui'
import { ChanceGraph } from './ChanceGraph'
import { Grade } from './Coach'
import { Export, type ExportProps } from './Export'
import type { GameReport, PhaseName } from './report'
import { REVIEW_GRADES, accuracy, costliest, countGrades, hadBetter, keyMoments, sideGrades, withoutGrade } from './review'
import { Story } from './Story'
import { YourOpening } from './YourOpening'

const PHASES: { id: PhaseName; label: string }[] = [
  { id: 'opening', label: 'Opening' },
  { id: 'middlegame', label: 'Middlegame' },
  { id: 'endgame', label: 'Endgame' },
]
const percent = (value: number | null | undefined) => (value === null || value === undefined ? '–' : `${Math.round(value)}%`)

interface SummaryProps {
  review: ReviewSnapshot
  /** What the game says about the student's play: the report, why there isn't one, or null while it's worked out. */
  report: GameReport | string | null
  onRetryReport: () => void
  /** The move on the board (1 = White's first), 0 for the start. */
  at: number
  /** How many of the game's moves are on the board. */
  here: number
  /** Show a move on the board, or if asked the engine's move in its place. It opens the move-by-move view. */
  onShow: (ply: number, withBest?: boolean) => void
  onPractice: (ply: number) => void
  /** Show a move mentioned in a comment on the board (null: back to what it showed). */
  onPreview: (move: MoveRef | null) => void
  /** Go through the game from its first move. */
  onStart: () => void
  headers?: ExportProps['headers']
  link?: ExportProps['link']
}

/** The game at a glance: how it ended, how each side played, its graph, what decided it, and the moves to go back to. */
export function Summary({ review, report, onRetryReport, at, here, onShow, onPractice, onPreview, onStart, headers, link }: SummaryProps) {
  return (
    <>
      {review.result && <h2>{review.result}</h2>}
      <Scoreboard review={review} report={typeof report === 'string' ? null : report} at={at} onShow={onShow} />
      <ChanceGraph review={review} selected={at} onSelect={onShow} />
      <Story report={report} onRetry={onRetryReport} onShow={onShow} />
      <YourOpening review={review} trying={null} onPreview={onPreview} />
      <KeyMoments review={review} onShow={onShow} onPractice={onPractice} onPreview={onPreview} />
      <Export review={review} at={here} headers={headers} link={link} />
      {review.plies.length > 0 && (
        <div className="rev-start">
          <Button variant="primary" icon="start" onClick={onStart} title="From the first move, one at a time (Enter)">Go through the game</Button>
        </div>
      )}
    </>
  )
}

/** Both sides, side by side: accuracy, how many moves of each grade, and accuracy in each part of the game. */
function Scoreboard({ review, report, at, onShow }: Pick<SummaryProps, 'review' | 'at' | 'onShow'> & { report: GameReport | null }) {
  // Every mark on the board is counted, the moves the game began with too. Accuracy is of the moves played in it.
  const [mine, theirs] = useMemo(() => [sideGrades(review, true, true), sideGrades(review, false, true)], [review])
  const [myCounts, theirCounts] = useMemo(() => [countGrades(mine), countGrades(theirs)], [mine, theirs])
  // The report's numbers once it's there; until then the same sum, done here.
  const scores = [
    report?.accuracy ?? accuracy(sideGrades(review, true)), report?.opponent_accuracy ?? accuracy(sideGrades(review, false)),
  ]
  const count = (side: MoveGrade[], who: string, grade: Classification, n: number) => {
    if (n === 0) return <span className="muted">0</span>
    // The next one after the move on the board, coming round to the first.
    const of = side.filter((g) => g.classification === grade)
    const next = of.find((g) => g.ply > at) ?? of[0]
    return (
      <button type="button" title="Show the next one on the board" aria-label={`${who}: ${n}. Show the next one on the board`} onClick={() => onShow(next.ply)}>
        {n}
      </button>
    )
  }
  return (
    <table className="rev-score" aria-label="How each side played">
      <thead>
        <tr><th scope="col">You</th><td /><th scope="col">Opponent</th></tr>
      </thead>
      <tbody className="rev-score-accuracy">
        <tr><td>{percent(scores[0])}</td><th scope="row">Accuracy</th><td>{percent(scores[1])}</td></tr>
      </tbody>
      <tbody>
        {REVIEW_GRADES.map((grade) => (
          <tr key={grade}>
            <td>{count(mine, 'You', grade, myCounts[grade])}</td>
            <th scope="row"><span><Grade of={grade} />{GRADE_META[grade].label}</span></th>
            <td>{count(theirs, 'Your opponent', grade, theirCounts[grade])}</td>
          </tr>
        ))}
      </tbody>
      <tbody aria-busy={!report}>
        {PHASES.map(({ id, label }) => (
          <tr key={id}>
            <td>{percent(report?.phases[id].accuracy)}</td>
            <th scope="row">{label}</th>
            <td>{percent(report?.opponent_phases?.[id].accuracy)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The student's moves worth going back to: the few that cost most first, and all of them on request. */
function KeyMoments({ review, onShow, onPractice, onPreview }: Pick<SummaryProps, 'review' | 'onShow' | 'onPractice' | 'onPreview'>) {
  const every = useMemo(() => keyMoments(review), [review])
  const worst = useMemo(() => costliest(every), [every])
  const [all, setAll] = useState(false)
  const moments = all || worst.length === 0 ? every : worst
  return (
    <section aria-label="Key moments">
      <div className="rev-heading">
        <h3>Key moments</h3>
        {worst.length > 1 && <Button size="small" icon="refresh" onClick={() => onPractice(worst[0].ply)}>Try these {worst.length} again</Button>}
      </div>
      {moments.length === 0 ? (
        <p className="muted">No mistakes worth going back to. Well played.</p>
      ) : (
        <ol className="rev-moments">
          {moments.map((grade) => (
            <li key={grade.ply}>
              <button type="button" className="rev-moment" onClick={() => onShow(grade.ply)} title="Show it on the board">
                <Grade of={grade.classification} />
                <strong>{moveLabel(grade.ply - 1, grade.san, review.fen)}</strong>
                <span className="muted">{GRADE_META[grade.classification].label}</span>
              </button>
              {grade.message && (
                <p>
                  {/* The game up to and including the move, which the comment's moves are read against. */}
                  <MoveRefText
                    text={withoutGrade(grade.message)} context={review.plies.slice(0, grade.ply).map((p) => p.uci)} fen={review.fen}
                    onPreview={onPreview}
                  />
                </p>
              )}
              {hadBetter(grade) && (
                <div className="rev-buttons">
                  <Button size="small" icon="refresh" onClick={() => onPractice(grade.ply)}>Try again</Button>
                  <Button size="small" variant="quiet" icon="eye" onClick={() => onShow(grade.ply, true)}>Best move</Button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      {every.length > worst.length && worst.length > 0 && (
        <Button size="small" variant="quiet" onClick={() => setAll(!all)}>
          {all ? 'Only the ones that cost most' : `Show all ${every.length} key moments`}
        </Button>
      )}
    </section>
  )
}
