import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Eval } from '../../api'
import { BEST_ARROW, MOVE_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { timeControl } from '../../board/clock'
import { buildGame, moveLabel, other, squaresOf } from '../../board/game'
import { MoveList } from '../../board/MoveList'
import type { BoardPreview } from '../../board/moveRefs'
import { openingOf } from '../../review/review'
import { ReviewStage } from '../../review/ReviewStage'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button, Chip, Icon } from '../../ui'
import { isTyping } from '../../ui/keys'
import { CoachPanel } from './CoachPanel'
import { ResultCard } from './ResultCard'
import { Setup } from './Setup'
import { ASSISTANCE } from './useCoachGame'
import './play.css'

const MODE_NAMES = { coached: 'Coached', graded: 'Graded', unassisted: 'Unassisted' }

/** Play: a game against a bot, with as much coaching as you want. */
export default function PlayPage() {
  const { coach, levels, connection, voiceAvailable, pending, startPending, cancelPending } = useApp()
  const { parts, query } = useRoute()
  const { phase, plies, userColor, actions } = coach
  const from = parts[1] === 'from' && pending
  // An address can say how to play as well as who: /play/new?bot=wren&time=10%2B5&mode=graded. (A bare + arrives as a
  // space.)
  const time = timeControl(query.get('time')?.replace(' ', '+') ?? '')?.id
  const mode = ASSISTANCE.find((m) => m === query.get('mode'))
  const settingUp = phase === 'setup' || parts[1] === 'new'

  // A move from a coach message shown on the board instead of the game.
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // Looking at a move snaps to it; real moves glide.
  const [instant, setInstant] = useState(false)
  useEffect(() => setInstant(false), [plies.length])

  // Looking back at an earlier position (the number of moves played by then); null for the current one. It never
  // changes the game.
  const [viewPly, setViewPly] = useState<number | null>(null)
  const viewing = viewPly !== null && viewPly >= 1 && viewPly < plies.length ? viewPly : null
  const pliesBefore = useRef(plies.length)
  useEffect(() => {
    // A take-back or a new game ends the look back; the opponent's move doesn't.
    if (plies.length < pliesBefore.current) setViewPly(null)
    pliesBefore.current = plies.length
  }, [plies.length])
  const stepTo = (ply: number | null) => {
    setInstant(true)
    setViewPly(ply === null || ply >= plies.length ? null : Math.max(1, ply))
  }

  // In a coached game you can play on from the position you're looking at: moving there takes back what came after.
  const yourTurnThere = viewing !== null && viewing % 2 === (userColor === 'white' ? 0 : 1)
  const canPlayHere = coach.coached && viewing !== null && phase !== 'bot' && phase !== 'grading'
  const playFromHere = (uci?: string) => {
    if (viewing === null) return
    actions.rewindTo(viewing)
    if (uci) actions.playMove(uci)
  }
  const browse = useMemo((): BoardPreview | null => {
    if (viewing === null) return null
    const ply = plies[viewing - 1]
    return {
      fen: buildGame(plies.slice(0, viewing)).fen(),
      ...squaresOf(ply.uci),
      played: true,
      badge: coach.gradesHidden ? undefined : ply.grade?.classification,
      label: `${moveLabel(viewing - 1, ply.san)} · an earlier position${canPlayHere && yourTurnThere ? '. Move to play on from here.' : ''}`,
    }
  }, [viewing, plies, coach.gradesHidden, canPlayHere, yourTurnThere])
  const shown = settingUp ? null : (preview ?? browse)
  const shownGame = useMemo(() => (shown ? new Chess(shown.fen) : null), [shown])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || settingUp || coach.reviewOpen) return
      if (e.key === 'ArrowLeft') stepTo((viewing ?? plies.length) - 1)
      else if (e.key === 'ArrowRight' && viewing !== null) stepTo(viewing + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  // The server is back: carry on from the move that didn't get through.
  useEffect(() => {
    if (connection > 0 && phase === 'error') actions.retryFailed()
  }, [connection])

  if (from || settingUp) {
    const playing = phase !== 'setup' && phase !== 'over' ? (coach.level?.name ?? 'your opponent') : null
    return (
      <Setup
        key={from ? 'from' : query.toString()}
        wanted={query.get('bot')}
        assistance={mode ?? coach.assistance}
        timing={time ?? coach.timeControl}
        from={from || undefined}
        playing={playing}
        onStart={({ bot, color, assistance, timing, practising }) => {
          if (from) {
            actions.setTimeControl(timing)
            startPending(bot, assistance)
            actions.setStartedFrom(from.name)
            return
          }
          actions.newGame(color, bot, assistance, timing, practising && { name: practising.name, moves: practising.moves })
          navigate('/play', { replace: true })
        }}
        onCancel={from ? cancelPending : phase === 'setup' ? undefined : () => navigate('/play', { replace: true })}
      />
    )
  }

  if (coach.reviewOpen && coach.review) {
    return <ReviewStage review={coach.review} onClose={actions.closeReview} />
  }

  const last = plies.at(-1)
  const userChar = userColor === 'white' ? 'w' : 'b'
  const evaluation: Eval | null =
    viewing !== null
      ? (coach.evals[viewing] ?? null)
      : (coach.evals.slice(0, plies.length + 1).findLast((e) => e != null) ?? null)
  const board: BoardProps =
    shown && shownGame
      ? {
          game: shownGame,
          orientation: userColor,
          interactive: shown === browse && canPlayHere && yourTurnThere,
          userColor: userChar,
          lastMove: { from: shown.from, to: shown.to },
          badge: shown.badge ? { square: shown.to, classification: shown.badge } : null,
          arrows: shown.played ? [] : [{ startSquare: shown.from, endSquare: shown.to, color: MOVE_ARROW }],
          onMove: (uci) => playFromHere(uci),
          caption: shown.label,
        }
      : {
          game: coach.game,
          orientation: userColor,
          interactive: phase === 'user' && coach.game.turn() === userChar,
          userColor: userChar,
          lastMove: last ? squaresOf(last.uci) : null,
          badge: last?.grade && !coach.gradesHidden ? { square: last.uci.slice(2, 4), classification: last.grade.classification } : null,
          arrows: coach.hintArrow ? [{ startSquare: coach.hintArrow.from, endSquare: coach.hintArrow.to, color: BEST_ARROW }] : [],
          onMove: actions.playMove,
          highlight: coach.pieceHint,
        }

  const { level, outcome } = coach
  const opening = openingOf(plies)
  const rematch = () => {
    if (!level) return
    if (coach.setPlies) {
      const start = plies.slice(0, coach.setPlies).map((p) => p.uci)
      actions.playOnFrom(start, userColor, level, coach.assistance, `The same position again, against ${level.name}.`)
      if (coach.startedFrom) actions.setStartedFrom(coach.startedFrom)
    } else {
      // With an opening to practise, the student keeps the side it's for.
      actions.newGame(coach.practising ? userColor : other(userColor), level, coach.assistance, coach.timeControl, coach.practising)
    }
  }
  return (
    <BoardStage
      title={`You against ${level?.name ?? 'your opponent'}`}
      meta={
        <>
          <Chip>{MODE_NAMES[coach.assistance]}</Chip>
          {opening && <span className="opening-name">{opening.name}</span>}
        </>
      }
      actions={<Button size="small" icon="plus" to="/play/new">New game</Button>}
      board={{ ...board, animate: !instant }}
      // Nothing during an unassisted game: it would give away whether there's something to find.
      evaluation={coach.gradesHidden ? undefined : evaluation}
      clock={coach.clock}
      names={(side) => (side === userColor ? 'You' : (level?.name ?? 'Opponent'))}
      toMove={phase === 'over' ? null : coach.game.turn() === 'w' ? 'white' : 'black'}
    >
      {outcome ? (
        <ResultCard
          outcome={outcome}
          level={level}
          levels={levels}
          plies={plies}
          setPlies={coach.setPlies}
          userColor={userColor}
          assistance={coach.assistance}
          recorded={coach.recorded}
          canReview={coach.canReview}
          onReview={actions.openReview}
          onRematch={rematch}
          onRecordAgain={actions.recordAgain}
        />
      ) : (
        <CoachPanel
          messages={coach.messages}
          phase={phase}
          level={level}
          played={plies.length}
          greeting={plies.length - coach.setPlies < 2}
          canShowBest={!!coach.pendingRetry?.best_move}
          onTryAgain={() => actions.tryAgain(false)}
          onShowBest={() => actions.tryAgain(true)}
          onContinue={actions.continueGame}
          onRetryFailed={actions.retryFailed}
          canIdea={coach.canIdea}
          onIdea={actions.requestIdea}
          canPiece={coach.canPiece}
          pieceStep={coach.pieceStep}
          onPiece={actions.revealPiece}
          canReview={coach.canReview}
          onReview={actions.openReview}
          coached={coach.coached}
          onPreview={(move) => {
            setInstant(true)
            setPreview(move)
          }}
        />
      )}
      <MoveList
        plies={plies}
        showGrades={!coach.gradesHidden}
        current={(viewing ?? plies.length) - 1}
        onSelect={(index) => stepTo(index + 1)}
      />
      <div className="move-nav" aria-label="Step through the game">
        <button onClick={() => stepTo(1)} disabled={plies.length < 2 || viewing === 1} title="First move"><Icon name="first" /></button>
        <button onClick={() => stepTo((viewing ?? plies.length) - 1)} disabled={(viewing ?? plies.length) <= 1} title="Previous move (←)"><Icon name="left" /></button>
        <button onClick={() => viewing !== null && stepTo(viewing + 1)} disabled={viewing === null} title="Next move (→)"><Icon name="right" /></button>
        <button onClick={() => stepTo(null)} disabled={viewing === null} title="Back to the game"><Icon name="last" /></button>
        {voiceAvailable && coach.coached && (
          <button
            onClick={() => actions.setVoice(!coach.voice)} aria-pressed={coach.voice}
            title={coach.voice ? 'The coach is reading comments aloud' : 'Have the coach read comments aloud'}
          >
            <Icon name={coach.voice ? 'sound' : 'mute'} /> Voice
          </button>
        )}
        {!outcome && !canPlayHere && <Resign key={coach.id} onResign={actions.resign} />}
      </div>
      {canPlayHere && (
        <Button variant={outcome ? 'plain' : 'primary'} onClick={() => playFromHere()} title="Take back everything after this position and play on">
          Play from here
        </Button>
      )}
    </BoardStage>
  )
}

/** Giving up the game, asked twice: there's no taking it back. */
function Resign({ onResign }: { onResign: () => void }) {
  const [asking, setAsking] = useState(false)
  useEffect(() => {
    if (!asking) return
    const timer = setTimeout(() => setAsking(false), 4000)
    return () => clearTimeout(timer)
  }, [asking])
  return (
    <button className={asking ? 'play-resign' : ''} onClick={() => (asking ? onResign() : setAsking(true))} title="Give up this game">
      <Icon name="flag" /> {asking ? 'Really resign?' : 'Resign'}
    </button>
  )
}
