import type { ReactNode } from 'react'
import { startOf, type ReviewSnapshot } from '../board/game'
import type { MoveRef } from '../board/moveRefs'
import { Tabs } from '../ui'
import { ChanceGraph } from './ChanceGraph'
import type { ExportProps } from './Export'
import { Moves } from './Moves'
import type { GameReport } from './report'
import { Summary } from './Summary'

/** The two halves of a review: the game at a glance, and the game a move at a time. */
export type ReviewTab = 'summary' | 'moves'
const TABS: { id: ReviewTab; label: string }[] = [
  { id: 'summary', label: 'Summary' },
  { id: 'moves', label: 'Move by move' },
]

interface GameReviewProps {
  tab: ReviewTab
  onTab: (tab: ReviewTab) => void
  review: ReviewSnapshot
  /** What the game says about the student's play: the report, why there isn't one, or null while it's worked out. */
  report: GameReport | string | null
  onRetryReport: () => void
  /** The move on the board (1 = White's first), 0 for the start. */
  at: number
  /** How many of the game's moves are on the board. */
  here: number
  /** The coach on the move that's on the board. */
  coach: ReactNode
  /** The buttons that step through the game. */
  steps: ReactNode
  onSelect: (ply: number, withBest?: boolean) => void
  /** The same, bringing the board into view if it's been scrolled away. */
  onShow: (ply: number, withBest?: boolean) => void
  onPractice: (ply: number) => void
  /** Show a move mentioned in a comment on the board (null: back to what it showed). */
  onPreview: (move: MoveRef | null) => void
  /** Go through the game from its first move. */
  onStart: () => void
  headers?: ExportProps['headers']
  link?: ExportProps['link']
}

/**
 * Beside the board in a review. The summary comes first: the result, both sides' play in numbers, the graph, what
 * decided it and the moves to go back to. Move by move has the coach's comment on top, every move under it, and the
 * graph and the step buttons at the bottom, all in view at once.
 */
export function GameReview({
  tab, onTab, review, report, onRetryReport, at, here, coach, steps, onSelect, onShow, onPractice, onPreview, onStart, headers, link,
}: GameReviewProps) {
  return (
    <div className={`rev ${tab}`}>
      <Tabs options={TABS} value={tab} onChange={onTab} label="Parts of the review" />
      {tab === 'summary' ? (
        <Summary
          review={review} report={report} onRetryReport={onRetryReport} at={at} here={here} onShow={onShow} onPractice={onPractice}
          onPreview={onPreview} onStart={onStart} headers={headers} link={link}
        />
      ) : (
        <>
          {/* On a phone these two are under the board instead (ReviewStage). */}
          <div className="rev-wide rev-coach-slot">{coach}</div>
          <Moves plies={review.plies} current={at} onSelect={onSelect} start={startOf(review.fen)} />
          <ChanceGraph review={review} selected={at} onSelect={onSelect} compact />
          <div className="rev-wide">{steps}</div>
        </>
      )}
    </div>
  )
}
