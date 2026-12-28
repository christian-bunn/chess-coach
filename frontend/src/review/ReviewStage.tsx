import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Eval, MoveGrade } from '../api'
import { BEST_ARROW, MOVE_ARROW } from '../board/arrows'
import { gradeTint } from '../board/grades'
import type { BoardProps } from '../board/Board'
import { BoardStage } from '../board/BoardStage'
import type { ReviewSnapshot } from '../board/game'
import { analyseAddress } from '../board/links'
import type { BoardPreview } from '../board/moveRefs'
import { StepButton, StepButtons } from '../board/StepButtons'
import { useMoveKeys } from '../board/useMoveKeys'
import { Button, Icon } from '../ui'
import { isTyping } from '../ui/keys'
import { Coach, PracticeBox } from './Coach'
import { GameReview, type ReviewTab } from './GameReview'
import { fetchReport, type GameReport } from './report'
import { costliest, hadBetter, keyMoments, mistakes, openingOf, previewMove } from './review'
import './review.css'
import { useLead } from './useLead'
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
  /** The move to open at (1 = White's first, 0 = before it), instead of the end of the game. */
  start?: number
  /** Open with that move compared with the engine's better one. */
  startWithBest?: boolean
  /** Told which move is on the board each time it changes. */
  onMove?: (ply: number) => void
  /** The way back to this review at a move, for a game played on from there. Without it, that's the Play page. */
  address?: (ply: number) => string
  /** What's known about the game, for its PGN: White, Black, Date, Result. */
  headers?: Record<string, string | null | undefined>
  /** The game's own page on Chess.com or Lichess. */
  link?: { href: string; label: string } | null
  /** What a flip of the board belongs to, where the page's address doesn't say (the review after a game in Play). */
  flipKey?: string
  /** Handed the grades of the moves that were on the board when the game began, once they've been worked out here,
   * for a page that can keep them with the game. */
  onLead?: (grades: MoveGrade[]) => void
}

const AUTOPLAY = 1000 // milliseconds a move

/** On a phone the board may have been scrolled away: bring it back to look at a move on it. */
function showBoard() {
  if (window.matchMedia('(max-width: 1000px)').matches) document.querySelector('.content')?.scrollTo({ top: 0, behavior: 'smooth' })
}

/** A game gone over: first at a glance, then a move at a time with the coach, and its mistakes tried again. */
export function ReviewStage({
  review: kept, title = 'Game review', subtitle, back, onClose, closeLabel = 'Back to the game', actions, report: known, start,
  startWithBest = false, onMove, address, headers, link, flipKey, onLead,
}: ReviewStageProps) {
  // What's shown has marks on the moves the game began with too. What's reported on is the game as it was kept.
  const review = useLead(kept, onLead)
  const last = review.plies.length
  const opensAt = start !== undefined && Number.isInteger(start) && start >= 0 && start <= last ? start : null
  // Opened at a move, it's that move that's wanted; otherwise the game at a glance comes first.
  const [tab, setTab] = useState<ReviewTab>(opensAt !== null ? 'moves' : 'summary')
  // `best`: this one move, with the engine's better one drawn beside it. It ends with the next step.
  const [view, setView] = useState({ ply: opensAt ?? last, best: opensAt !== null && startWithBest })
  // The engine's better move as an arrow, on every move until it's switched off.
  const [bestOn, setBestOn] = useState(false)
  const [playing, setPlaying] = useState(false)
  // While trying a move again: how far back in the game they're looking, or null for the position being tried.
  const [lookingAt, setLookingAt] = useState<number | null>(null)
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
    fetchReport(kept, controller.signal).then(setReport, (e: Error) => {
      if (!controller.signal.aborted) setReport(e.message)
    })
    return () => controller.abort()
  }, [kept, known, asked])

  const show = (ply: number, best = false) => {
    setPreview(null)
    setLookingAt(null)
    setView({ ply, best })
    if (ply !== view.ply) onMove?.(ply)
  }
  // Looking at a move, however it was picked, is going through the game: the coach's comment on it comes with it.
  const select = (ply: number, best = false) => {
    practice.stop()
    setPlaying(false)
    setInstant(true)
    setTab('moves')
    show(Math.min(last, Math.max(0, ply)), best)
  }
  const startPractice = (ply: number) => {
    setPlaying(false)
    setInstant(false)
    setTab('moves')
    show(ply)
    practice.start(ply)
    showBoard()
  }
  const open = (to: ReviewTab) => {
    // The summary has nowhere to say how a try is going.
    if (to === 'summary') practice.stop()
    setPreview(null)
    setTab(to)
  }
  const fromTheTop = () => select(Math.min(1, last))

  // The game playing itself, a move at a time. From the end it starts over.
  const play = () => {
    setInstant(false)
    show(view.ply >= last ? 0 : view.ply)
    setPlaying(true)
  }
  const advance = useRef(() => {})
  advance.current = () => {
    show(Math.min(last, view.ply + 1))
    if (view.ply + 1 >= last) setPlaying(false)
  }
  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => advance.current(), AUTOPLAY)
    return () => clearInterval(timer)
  }, [playing])

  // Trying a move again, the steps go back over the game so far without ending the try. The last of them is the
  // position being tried, or the move they've just tried on it.
  const trial = practice.practice
  const lastLook = trial ? trial.ply - 1 + (trial.tried ? 1 : 0) : 0
  const look = trial && lookingAt !== null && lookingAt < lastLook ? lookingAt : null
  const lookAt = (ply: number) => {
    setPreview(null)
    setInstant(true)
    setLookingAt(ply >= lastLook ? null : Math.max(0, ply))
  }
  const tryAgain = () => {
    setPreview(null)
    setLookingAt(null)
    practice.tryAgain()
  }
  const showBest = () => {
    setPreview(null)
    setLookingAt(null)
    practice.showBest()
  }
  const at = trial ? (look ?? lastLook) : view.ply
  const end = trial ? lastLook : last
  const step = trial ? lookAt : select
  useMoveKeys({ back: () => step(at - 1), forward: () => step(at + 1), first: () => step(0), last: () => step(end) })

  const wrong = useMemo(() => mistakes(review).map((g) => g.ply), [review])
  const wrongBefore = wrong.findLast((ply) => ply < view.ply)
  const wrongAfter = wrong.find((ply) => ply > view.ply)
  // After one of the costliest mistakes comes the next of those; after any other, the next of any kind.
  const next = useMemo(() => {
    const ply = practice.practice?.ply
    if (!ply) return null
    const every = keyMoments(review).filter(hadBetter)
    const worst = costliest(every)
    return (worst.some((g) => g.ply === ply) ? worst : every).find((g) => g.ply > ply)?.ply ?? null
  }, [review, practice.practice?.ply])
  /** What a key does here, if anything. */
  const action = (key: string, onButton: boolean): (() => void) | null => {
    const status = trial?.status
    if (!status) {
      if (key === 'enter' && tab === 'summary' && !onButton) return fromTheTop
      if (key === 'n' && wrongAfter !== undefined) return () => select(wrongAfter, true)
      if (key === 'p' && wrongBefore !== undefined) return () => select(wrongBefore, true)
      return null
    }
    if (key === 's' && (status === 'thinking' || status === 'wrong')) return showBest
    if (key === 'r' && (status === 'wrong' || status === 'error' || status === 'shown')) return tryAgain
    // Enter and Space do what the main button says: the next one, or another try.
    if ((key !== 'enter' && key !== ' ') || onButton) return null
    if (status === 'wrong' || status === 'error') return tryAgain
    if (status === 'right' || status === 'shown') return next ? () => startPractice(next) : practice.stop
    return null
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const act = action(e.key.toLowerCase(), (e.target as HTMLElement).closest?.('button, a, summary') != null)
      if (!act) return
      // Taken before the board sees it: Space would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      act()
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  })

  const viewed = useMemo(
    () => (view.ply > 0 ? previewMove(review, view.ply, view.best || bestOn) : null),
    [review, view, bestOn],
  )
  // How many of the game's moves are on the board.
  const here = trial ? trial.ply - 1 : view.ply
  const looked = useMemo(() => (look ? previewMove(review, look) : null), [review, look])
  const trying = look === null ? practice.board : null
  const shown = preview ?? (trying ? null : look !== null ? looked : viewed)
  // Before the first move there's no move to show: the position the game began from, set up or not.
  const game = useMemo(() => new Chess(shown?.fen ?? review.fen ?? undefined), [shown, review.fen])
  const board: BoardProps =
    trying && !preview
      ? {
          game: trying.game,
          orientation: review.userColor,
          interactive: trying.interactive,
          userColor: review.userColor === 'white' ? 'w' : 'b',
          lastMove: trying.lastMove,
          moveColour: trying.badge && gradeTint(trying.badge.classification),
          badge: trying.badge,
          arrows: trying.best ? [{ startSquare: trying.best.from, endSquare: trying.best.to, color: BEST_ARROW }] : [],
          onMove: (uci) => {
            setInstant(false)
            void practice.play(uci)
          },
        }
      : {
          game,
          orientation: review.userColor,
          interactive: false,
          userColor: 'w',
          lastMove: shown ? { from: shown.from, to: shown.to } : null,
          // The two squares take the colour of the mark on the piece.
          moveColour: shown?.badge && gradeTint(shown.badge),
          badge: shown?.badge ? { square: shown.to, classification: shown.badge } : null,
          arrows: shown
            ? [
                ...(shown.played ? [] : [{ startSquare: shown.from, endSquare: shown.to, color: MOVE_ARROW }]),
                ...(shown.best ? [{ startSquare: shown.best.from, endSquare: shown.best.to, color: BEST_ARROW }] : []),
              ]
            : [],
          onMove: () => {},
        }

  // The bar follows the position on the board: the move being looked at (or the position before it, when comparing
  // with the best move), or the move just tried.
  const evaluation: Eval | null = look !== null
    ? (review.evals[look] ?? null)
    : ((trial?.attempt?.eval_after ?? review.evals[here]) ?? null)

  const steps = (
    <StepButtons at={at} of={end} onStep={step}>
      {!trial && (
        <>
          <MistakeButton
            label="Previous mistake (P)" disabled={wrongBefore === undefined} onClick={() => select(wrongBefore!, true)} icon="left"
          />
          <MistakeButton
            label="Next mistake (N)" disabled={wrongAfter === undefined} onClick={() => select(wrongAfter!, true)} icon="right"
          />
          <StepButton
            icon={playing ? 'pause' : 'start'} label={playing ? 'Pause' : 'Play through the game'} disabled={last === 0}
            onClick={() => (playing ? setPlaying(false) : play())}
          />
        </>
      )}
    </StepButtons>
  )
  /** A move mentioned in a comment, on the board for as long as it's pointed at. */
  const peek = (move: BoardPreview | null) => {
    setInstant(true)
    setPreview(move)
  }
  const box = trial && (
    <PracticeBox
      practice={trial}
      review={review}
      onPreview={peek}
      onTryAgain={tryAgain}
      onShowBest={showBest}
      onStop={practice.stop}
      onNext={next === null ? null : () => startPractice(next)}
    />
  )
  const opening = review.fen ? 'From a set position' : openingOf(review.plies)?.name
  const moves = useMemo(() => review.plies.map((p) => p.uci), [review])
  const coach = (
    <Coach
      review={review}
      ply={view.ply}
      withBest={view.best || bestOn}
      onBest={(on) => {
        setInstant(true)
        setPreview(null)
        setBestOn(on)
        if (!on) setView({ ply: view.ply, best: false })
      }}
      onPreview={peek}
      onStep={select}
      practice={trial}
      practiceBox={box}
      onPractice={startPractice}
      onSummary={() => open('summary')}
      analyseLink={analyseAddress({ fen: review.fen ?? undefined, moves, at: here, side: review.userColor })}
      playBack={address?.(view.ply) ?? '/play'}
    />
  )
  return (
    <BoardStage
      title={title}
      back={back}
      flipKey={flipKey}
      meta={
        <>
          {subtitle && <span>{subtitle}</span>}
          {opening && <span className="opening-name">{opening}</span>}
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
      // What's missing from a position that was set up was never taken.
      taken={!review.fen}
      under={
        // On a phone the panel is below the board, so what goes with the board comes straight under it.
        <div className="rev-narrow">
          {steps}
          {tab === 'moves' && coach}
        </div>
      }
    >
      <GameReview
        tab={tab}
        onTab={open}
        review={review}
        report={report}
        onRetryReport={() => setAsked((n) => n + 1)}
        at={view.ply}
        here={here}
        coach={coach}
        steps={steps}
        onSelect={select}
        onShow={(ply, best) => {
          select(ply, best)
          showBoard()
        }}
        onPractice={startPractice}
        onPreview={peek}
        onStart={fromTheTop}
        headers={headers}
        link={link}
      />
    </BoardStage>
  )
}

/** To the mistake before or after this one: an arrow with the "?" a bad move is marked with. */
function MistakeButton({ label, icon, disabled, onClick }: { label: string; icon: 'left' | 'right'; disabled: boolean; onClick: () => void }) {
  return (
    <button type="button" className={`rev-mistake ${icon}`} title={label} aria-label={label} disabled={disabled} onClick={onClick}>
      <Icon name={icon} />
      <b>?</b>
    </button>
  )
}
