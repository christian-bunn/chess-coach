import { Chess } from 'chess.js'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import type { Eval } from '../api'
import { BEST_ARROW, MOVE_ARROW } from '../board/arrows'
import type { BoardProps } from '../board/Board'
import { BoardStage } from '../board/BoardStage'
import { buildGame, squaresOf, type ReviewSnapshot } from '../board/game'
import type { BoardPreview } from '../board/moveRefs'
import { isTyping } from '../ui/keys'
import { GameReview } from './GameReview'
import { openingOf, previewMove } from './review'
import { useReviewPractice } from './useReviewPractice'

interface ReviewStageProps {
  review: ReviewSnapshot
  title?: ReactNode
  /** A line under the title: who it was against, and when. */
  subtitle?: string
  onClose: () => void
  closeLabel?: string
  /** Buttons at the top of the review: saving it, deleting it. */
  actions?: ReactNode
  /** Above the review's own contents, e.g. the one thing to work on. */
  lead?: ReactNode
}

/** A game gone over move by move: the board, the graph, the moments that mattered, and trying them again. */
export function ReviewStage({ review, title = 'Game review', subtitle, onClose, closeLabel, actions, lead }: ReviewStageProps) {
  const [view, setView] = useState<{ ply: number; withBest: boolean } | null>(null)
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // Looking at a move snaps to it; a move the student makes glides.
  const [instant, setInstant] = useState(true)
  const practice = useReviewPractice(review)

  const select = (ply: number | null, withBest = false) => {
    practice.stop()
    setInstant(true)
    setView(ply === null ? null : { ply, withBest })
  }
  const step = (by: number) => {
    if (practice.practice) return
    const from = view?.ply ?? (by < 0 ? review.plies.length + 1 : 0)
    select(Math.min(review.plies.length, Math.max(1, from + by)))
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e)) return
      if (e.key === 'ArrowLeft') step(-1)
      else if (e.key === 'ArrowRight') step(1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const viewed = useMemo(() => (view ? previewMove(review, view.ply, view.withBest) : null), [review, view])
  const trying = practice.board
  const shown = preview ?? (trying ? null : viewed)
  const game = useMemo(() => (shown ? new Chess(shown.fen) : buildGame(review.plies)), [shown, review])
  const last = review.plies.at(-1)
  const userColor = review.userColor === 'white' ? 'w' : 'b'

  const board: BoardProps =
    trying && !preview
      ? {
          game: trying.game,
          orientation: review.userColor,
          interactive: trying.interactive,
          userColor,
          lastMove: trying.lastMove,
          badge: trying.badge,
          arrows: trying.best ? [{ startSquare: trying.best.from, endSquare: trying.best.to, color: BEST_ARROW }] : [],
          onMove: (uci) => void practice.play(uci),
          caption: trying.caption,
        }
      : {
          game,
          orientation: review.userColor,
          interactive: false,
          userColor,
          lastMove: shown ? { from: shown.from, to: shown.to } : last ? squaresOf(last.uci) : null,
          badge: shown
            ? shown.badge ? { square: shown.to, classification: shown.badge } : null
            : last?.grade ? { square: last.uci.slice(2, 4), classification: last.grade.classification } : null,
          arrows: [
            ...(shown && !shown.played ? [{ startSquare: shown.from, endSquare: shown.to, color: MOVE_ARROW }] : []),
            ...(shown?.best ? [{ startSquare: shown.best.from, endSquare: shown.best.to, color: BEST_ARROW }] : []),
          ],
          onMove: () => {},
          caption: shown?.label,
        }

  // The bar follows the position on the board: the move being looked at (or the position before it, when comparing
  // with the best move), or the move just tried.
  const evaluation: Eval | null = practice.practice
    ? (practice.practice.attempt?.eval_after ?? review.evals[practice.practice.ply - 1] ?? null)
    : view
      ? (review.evals[viewed?.played ? view.ply : view.ply - 1] ?? null)
      : (review.evals.at(-1) ?? null)

  const opening = openingOf(review.plies)
  return (
    <BoardStage
      title={title}
      meta={opening && <span className="opening-name">{opening.name}</span>}
      board={{ ...board, animate: !instant }}
      evaluation={evaluation}
    >
      {lead}
      <GameReview
        review={review}
        selected={practice.practice?.ply ?? view?.ply ?? null}
        onSelect={select}
        withBest={view?.withBest ?? false}
        practice={practice.practice}
        onPractice={(ply) => {
          setView(null)
          setInstant(false)
          practice.start(ply)
        }}
        onTryAgain={practice.tryAgain}
        onShowBest={practice.showBest}
        onStopPractice={practice.stop}
        onPreview={(move) => {
          setInstant(true)
          setPreview(move)
        }}
        onClose={onClose}
        closeLabel={closeLabel}
        subtitle={subtitle}
        actions={actions}
      />
    </BoardStage>
  )
}
