import { Chess } from 'chess.js'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import type { Eval } from '../api'
import { BEST_ARROW, MOVE_ARROW } from '../board/arrows'
import type { BoardProps } from '../board/Board'
import { BoardStage } from '../board/BoardStage'
import type { ReviewSnapshot } from '../board/game'
import type { BoardPreview } from '../board/moveRefs'
import { Button } from '../ui'
import { isTyping } from '../ui/keys'
import { GameReview, PracticeBox } from './GameReview'
import { StepButtons } from './Moves'
import { fetchReport, type GameReport } from './report'
import { costliest, hadBetter, keyMoments, openingOf, previewMove } from './review'
import './review.css'
import { useReviewPractice } from './useReviewPractice'

interface ReviewStageProps {
  review: ReviewSnapshot
  title?: ReactNode
  /** Who it was against, and when. */
  subtitle?: ReactNode
  /** Where it's opened from: a page, or something to do. */
  back?: { to: string; label: string }
  onClose?: () => void
  closeLabel?: string
  /** Buttons beside the title. */
  actions?: ReactNode
  /** What the game says about the student's play, if it's been worked out already. Otherwise it's asked for. */
  report?: GameReport | null
  /** The move to open at (1 = White's first), instead of the end of the game. */
  start?: number
}

/** On a phone the board may have been scrolled away: bring it back to look at a move on it. */
function showBoard() {
  if (window.matchMedia('(max-width: 1000px)').matches) document.querySelector('.content')?.scrollTo({ top: 0, behavior: 'smooth' })
}

/** A game gone over move by move: its story, the graph, the moments that mattered, and trying them again. */
export function ReviewStage({
  review, title = 'Game review', subtitle, back, onClose, closeLabel = 'Back to the game', actions, report: known, start,
}: ReviewStageProps) {
  const last = review.plies.length
  const [view, setView] = useState({ ply: start && start <= last ? start : last, withBest: !!start })
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // Looking at a move snaps to it; a move the student makes glides.
  const [instant, setInstant] = useState(true)
  const practice = useReviewPractice(review)

  const [report, setReport] = useState<GameReport | string | null>(known ?? null)
  const [asked, setAsked] = useState(0)
  useEffect(() => {
    if (known) {
      setReport(known)
      return
    }
    const controller = new AbortController()
    setReport(null)
    fetchReport(review, controller.signal).then(setReport, (e: Error) => {
      if (!controller.signal.aborted) setReport(e.message)
    })
    return () => controller.abort()
  }, [review, known, asked])

  const select = (ply: number, withBest = false) => {
    practice.stop()
    setPreview(null)
    setInstant(true)
    setView({ ply: Math.min(last, Math.max(0, ply)), withBest })
  }
  const startPractice = (ply: number) => {
    setPreview(null)
    setInstant(false)
    setView({ ply, withBest: false })
    practice.start(ply)
    showBoard()
  }
  // After one of the costliest mistakes comes the next of those; after any other, the next of any kind.
  const next = useMemo(() => {
    const ply = practice.practice?.ply
    if (!ply) return null
    const every = keyMoments(review).filter(hadBetter)
    const worst = costliest(every)
    return (worst.some((g) => g.ply === ply) ? worst : every).find((g) => g.ply > ply)?.ply ?? null
  }, [review, practice.practice?.ply])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e)) return
      const status = practice.practice?.status
      if (status) {
        // Enter does what the main button says: the next one, or another try.
        if (e.key !== 'Enter' || (e.target as HTMLElement).closest('button, a')) return
        if (status === 'wrong' || status === 'error') practice.tryAgain()
        else if (status === 'right' || status === 'shown') {
          if (next) startPractice(next)
          else practice.stop()
        }
        return
      }
      if (e.key === 'ArrowLeft') select(view.ply - 1)
      else if (e.key === 'ArrowRight') select(view.ply + 1)
      else if (e.key === 'Home') select(0)
      else if (e.key === 'End') select(last)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const viewed = useMemo(() => (view.ply > 0 ? previewMove(review, view.ply, view.withBest) : null), [review, view])
  const trying = practice.board
  const shown = preview ?? (trying ? null : viewed)
  const game = useMemo(() => new Chess(shown?.fen), [shown])
  const board: BoardProps =
    trying && !preview
      ? {
          game: trying.game,
          orientation: review.userColor,
          interactive: trying.interactive,
          userColor: review.userColor === 'white' ? 'w' : 'b',
          lastMove: trying.lastMove,
          badge: trying.badge,
          arrows: trying.best ? [{ startSquare: trying.best.from, endSquare: trying.best.to, color: BEST_ARROW }] : [],
          onMove: (uci) => void practice.play(uci),
        }
      : {
          game,
          orientation: review.userColor,
          interactive: false,
          userColor: 'w',
          lastMove: shown ? { from: shown.from, to: shown.to } : null,
          badge: shown?.badge ? { square: shown.to, classification: shown.badge } : null,
          arrows: shown
            ? [
                ...(shown.played ? [] : [{ startSquare: shown.from, endSquare: shown.to, color: MOVE_ARROW }]),
                ...(shown.best ? [{ startSquare: shown.best.from, endSquare: shown.best.to, color: BEST_ARROW }] : []),
              ]
            : [],
          onMove: () => {},
          // Only for a move from a comment: what's selected is described in the panel, and a caption covers pieces.
          caption: preview?.label,
        }

  // The bar follows the position on the board: the move being looked at (or the position before it, when comparing
  // with the best move), or the move just tried.
  const evaluation: Eval | null = practice.practice
    ? (practice.practice.attempt?.eval_after ?? review.evals[practice.practice.ply - 1] ?? null)
    : (review.evals[viewed && !viewed.played ? view.ply - 1 : view.ply] ?? null)

  const box = practice.practice && (
    <PracticeBox
      practice={practice.practice}
      review={review}
      onPreview={(move) => {
        setInstant(true)
        setPreview(move)
      }}
      onTryAgain={practice.tryAgain}
      onShowBest={practice.showBest}
      onStop={practice.stop}
      onNext={next === null ? null : () => startPractice(next)}
    />
  )
  const opening = openingOf(review.plies)
  const moves = review.plies.map((p) => p.uci).join(',')
  return (
    <BoardStage
      title={title}
      back={back}
      meta={
        <>
          {subtitle && <span>{subtitle}</span>}
          {opening && <span className="opening-name">{opening.name}</span>}
        </>
      }
      actions={
        <>
          {actions}
          {onClose && <Button size="small" icon="back" onClick={onClose}>{closeLabel}</Button>}
        </>
      }
      board={{ ...board, animate: !instant }}
      evaluation={evaluation}
      under={
        // On a phone the panel is below the board, so what goes with the board comes straight under it.
        <div className="rev-narrow">
          {box ?? <StepButtons at={view.ply} of={last} onStep={select} />}
        </div>
      }
    >
      <GameReview
        review={review}
        report={report}
        onRetryReport={() => setAsked((n) => n + 1)}
        at={view.ply}
        withBest={view.withBest}
        onSelect={select}
        onShow={(ply, withBest) => {
          select(ply, withBest)
          showBoard()
        }}
        practice={practice.practice}
        onPractice={startPractice}
        practiceBox={<div className="rev-wide">{box}</div>}
        onPreview={(move) => {
          setInstant(true)
          setPreview(move)
        }}
        analyseLink={`/analyse?moves=${moves}&at=${view.ply}&side=${review.userColor}`}
      />
    </BoardStage>
  )
}
