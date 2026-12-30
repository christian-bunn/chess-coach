import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Eval } from '../../api'
import { BEST_ARROW, MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { timeControl } from '../../board/clock'
import { buildGame, moveLabel, other, sideAt, squaresOf, startOf } from '../../board/game'
import { MoveList } from '../../board/MoveList'
import type { BoardPreview } from '../../board/moveRefs'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { usePrefs } from '../../prefs'
import { openingOf } from '../../review/review'
import { ReviewStage } from '../../review/ReviewStage'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button, Chip, Icon, type IconName } from '../../ui'
import { CoachPanel } from './CoachPanel'
import { facedLine } from './faced'
import { ResultCard } from './ResultCard'
import { Setup } from './Setup'
import { ASSISTANCE } from './useCoachGame'
import './play.css'

const MODE_NAMES = { coached: 'Coached', graded: 'Graded', unassisted: 'Unassisted' }

/** Play: a game against a bot, with as much coaching as you want. */
export default function PlayPage() {
  const { coach, levels, connection, voiceAvailable, pending, startPending, cancelPending } = useApp()
  const { evalBar, premoves } = usePrefs()
  // A move made while the opponent was thinking, to be played the moment the turn comes round: the move, and how
  // many moves the game had and which game it was, so that only the opponent's next move sets it off.
  const [queued, setQueued] = useState<{ uci: string; at: number; game: string } | null>(null)
  // How many moves there were when one made ahead of time was called off by a threat check, to say so.
  const [calledOff, setCalledOff] = useState<number | null>(null)
  const latest = useRef({ coach, queued })
  latest.current = { coach, queued }
  useEffect(() => {
    const { coach: now, queued: waiting } = latest.current
    if (!now.asking) setCalledOff(null)
    if (!waiting) return
    // A take-back, another game, the review, the end: it isn't wanted any more.
    if (now.id !== waiting.game || now.plies.length < waiting.at || now.elsewhere || now.reviewOpen || now.phase === 'over' || now.phase === 'setup') {
      setQueued(null)
      return
    }
    // The point of asking about a threat is to look before choosing a move, so one chosen before the threat was there
    // goes.
    if (now.asking) {
      setQueued(null)
      setCalledOff(now.plies.length)
      return
    }
    const mine = now.userColor === 'white' ? 'w' : 'b'
    if (now.phase !== 'user' || now.game.turn() !== mine) return
    setQueued(null)
    // Back at the student's turn with no new move (a move withdrawn to try again): nothing to answer.
    if (now.plies.length <= waiting.at) return
    // The position has changed since it was made, so it's played only if it's still a move. A pawn reaching the
    // last row becomes a queen: there's no one to ask.
    const from = waiting.uci.slice(0, 2)
    const to = waiting.uci.slice(2, 4)
    const found = now.game.moves({ square: from as Parameters<typeof now.game.get>[0], verbose: true }).find((m) => m.to === to)
    if (found) now.actions.playMove(`${from}${to}${found.promotion ? 'q' : ''}`)
  }, [coach.phase, coach.asking, coach.plies.length, coach.id, coach.elsewhere, coach.reviewOpen])
  const { parts, query } = useRoute()
  const { phase, plies, userColor, actions } = coach
  const from = parts[1] === 'from' && pending
  // An address can say how to play as well as who: /play/new?bot=wren&time=10%2B5&mode=graded&faced=1. (A bare + arrives
  // as a space. faced: 1 to have the bot open as the student's own opponents did, 0 not to.)
  const time = timeControl(query.get('time')?.replace(' ', '+') ?? '')?.id
  const mode = ASSISTANCE.find((m) => m === query.get('mode'))
  const settingUp = phase === 'setup' || parts[1] === 'new'

  // A move from a coach message shown on the board instead of the game.
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // Looking at a move snaps to it; real moves glide.
  const [instant, setInstant] = useState(false)
  useEffect(() => setInstant(false), [plies.length])

  // Looking back at an earlier position (the number of moves played by then); null for the current one. Looking never
  // changes the game, and a new move or a take-back ends it, so nobody is left on an old position while the game goes on.
  const [viewPly, setViewPly] = useState<number | null>(null)
  const viewing = viewPly !== null && viewPly >= 0 && viewPly < plies.length ? viewPly : null
  useEffect(() => setViewPly(null), [plies.length, coach.id])
  const stepTo = (ply: number | null) => {
    setInstant(true)
    setViewPly(ply === null || ply >= plies.length ? null : Math.max(0, ply))
  }

  // In a coached game you can play on from the position you're looking at: moving there takes back what came after. Once
  // the game is over that takes the button, so that a slip of the hand can't undo it.
  const yourTurnThere = viewing !== null && sideAt(viewing, coach.fen) === userColor
  // A position that was set up is as far back as its game goes.
  const canPlayHere = coach.coached && viewing !== null && viewing >= (coach.fen ? coach.setPlies : 0) && phase !== 'bot' && phase !== 'grading'
  const canMoveHere = canPlayHere && yourTurnThere && !coach.outcome
  const playFromHere = (uci?: string) => {
    if (viewing === null) return
    actions.rewindTo(viewing)
    if (uci) actions.playMove(uci)
    setInstant(false)
    setViewPly(null)
  }
  const browse = useMemo((): BoardPreview | null => {
    if (viewing === null) return null
    const fen = buildGame(plies.slice(0, viewing), coach.fen).fen()
    if (viewing === 0) return { fen, from: '', to: '', played: true, label: coach.fen ? 'the position it began from' : 'the starting position' }
    const ply = plies[viewing - 1]
    return {
      fen,
      ...squaresOf(ply.uci),
      played: true,
      badge: coach.gradesHidden ? undefined : ply.grade?.classification,
      label: moveLabel(viewing - 1, ply.san, coach.fen),
    }
  }, [viewing, plies, coach.fen, coach.gradesHidden])
  const shown = settingUp ? null : (preview ?? browse)
  const shownGame = useMemo(() => (shown ? new Chess(shown.fen) : null), [shown])

  useMoveKeys(
    settingUp || from || coach.reviewOpen
      ? null
      : {
          back: () => stepTo((viewing ?? plies.length) - 1),
          forward: () => viewing !== null && stepTo(viewing + 1),
          first: () => stepTo(0),
          last: () => stepTo(null),
        },
  )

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
        position={query.get('fen')}
        faced={{ 1: true, 0: false }[query.get('faced') ?? '']}
        playing={playing}
        onStart={({ bot, color, assistance, timing, practising, fen, faced }) => {
          actions.setFaced(faced)
          if (from) {
            actions.setTimeControl(timing)
            startPending(bot, assistance)
            actions.setStartedFrom(from.name)
            return
          }
          if (fen) {
            const side = color === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : color
            actions.setTimeControl(timing)
            actions.playOnFrom([], side, bot, assistance, `Playing from the position you set up, against ${bot.name} (about ${bot.rating}).`, fen)
            actions.setStartedFrom('position you set up')
            navigate('/play', { replace: true })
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
    // What a copy of the game should say about it: who it was against, when, and how it ended.
    const them = coach.level?.name ?? 'Opponent'
    const white = coach.userColor === 'white'
    const result = coach.outcome && { win: white ? '1-0' : '0-1', loss: white ? '0-1' : '1-0', draw: '1/2-1/2' }[coach.outcome.result]
    const headers = {
      White: white ? 'You' : them, Black: white ? them : 'You', Result: result || undefined,
      Date: new Date().toLocaleDateString('en-CA').replace(/-/g, '.'),
    }
    return <ReviewStage review={coach.review} onClose={actions.closeReview} headers={headers} flipKey={`game ${coach.id}`} />
  }

  const last = plies.at(-1)
  const userChar = userColor === 'white' ? 'w' : 'b'
  // While the opponent is thinking, the board takes a move ahead of time (see `queued`).
  const canQueue = premoves && viewing === null && (phase === 'bot' || phase === 'grading') && coach.game.turn() !== userChar
  // The question about a threat that's open, or the threat it was about, until the student moves.
  const check = coach.threatCheck?.at === plies.length ? coach.threatCheck : null
  const threat = check?.shown && squaresOf(check.shown.uci)
  const evaluation: Eval | null =
    viewing !== null
      ? (coach.evals[viewing] ?? null)
      : (coach.evals.slice(0, plies.length + 1).findLast((e) => e != null) ?? null)
  const board: BoardProps =
    shown && shownGame
      ? {
          game: shownGame,
          orientation: userColor,
          interactive: shown === browse && canMoveHere,
          userColor: userChar,
          lastMove: shown.from ? { from: shown.from, to: shown.to } : null,
          badge: shown.badge ? { square: shown.to, classification: shown.badge } : null,
          arrows: shown.played ? [] : [{ startSquare: shown.from, endSquare: shown.to, color: MOVE_ARROW }],
          onMove: (uci) => playFromHere(uci),
        }
      : {
          game: coach.game,
          orientation: userColor,
          interactive: phase === 'user' && coach.game.turn() === userChar,
          userColor: userChar,
          lastMove: last ? squaresOf(last.uci) : null,
          badge: last?.grade && !coach.gradesHidden ? { square: last.uci.slice(2, 4), classification: last.grade.classification } : null,
          arrows: [
            ...(threat ? [{ startSquare: threat.from, endSquare: threat.to, color: THREAT_ARROW }] : []),
            ...(coach.hintArrow ? [{ startSquare: coach.hintArrow.from, endSquare: coach.hintArrow.to, color: BEST_ARROW }] : []),
          ],
          // Touching what's threatened answers the coach's question. The touch still does what it always does.
          onTouch: coach.asking ? actions.answerThreat : undefined,
          onMove: actions.playMove,
          highlight: coach.pieceHint,
          onPremove: canQueue ? (uci) => setQueued(uci ? { uci, at: plies.length, game: coach.id } : null) : undefined,
          premove: queued ? squaresOf(queued.uci) : null,
        }

  const { level, outcome } = coach
  const opening = coach.fen ? 'From a set position' : openingOf(plies)?.name
  // With a position or an opening to practise, the student keeps the side it's for.
  const canSwap = !coach.setPlies && !coach.fen && !coach.practising
  const rematch = (swap: boolean) => {
    if (!level) return
    actions.setFaced(coach.faced)
    if (coach.setPlies || coach.fen) {
      const start = plies.slice(0, coach.setPlies).map((p) => p.uci)
      actions.playOnFrom(start, userColor, level, coach.assistance, `The same position again, against ${level.name}.`, coach.fen)
      if (coach.startedFrom) actions.setStartedFrom(coach.startedFrom)
    } else {
      actions.newGame(swap ? other(userColor) : userColor, level, coach.assistance, coach.timing ?? coach.timeControl, coach.practising)
    }
  }
  return (
    <BoardStage
      flipKey={`game ${coach.id}`}
      title={`You against ${level?.name ?? 'your opponent'}`}
      // With a way back, the game has the whole of a phone's screen (the tabs make way). It waits on Home.
      back={{ to: '/', label: 'Home' }}
      meta={
        <>
          <Chip>{MODE_NAMES[coach.assistance]}</Chip>
          {opening && <span className="opening-name">{opening}</span>}
        </>
      }
      actions={<Button size="small" icon="plus" to="/play/new">New game</Button>}
      board={{ ...board, animate: !instant }}
      // Nothing during an unassisted game: it would give away whether there's something to find.
      evaluation={coach.gradesHidden || !evalBar ? undefined : evaluation}
      clock={coach.clock}
      // What's missing from a position that was set up was never taken.
      taken={!coach.fen}
      names={(side) => (side === userColor ? 'You' : (level?.name ?? 'Opponent'))}
      toMove={phase === 'over' ? null : coach.game.turn() === 'w' ? 'white' : 'black'}
      under={
        <div className="play-under">
          <StepButtons at={viewing ?? plies.length} of={plies.length} onStep={stepTo} label="Step through the game" />
          {viewing !== null && browse && (
            <div className="play-back">
              <span role="status">
                Looking back at {browse.label}.{canMoveHere && ' Moving a piece here takes back what came after.'}
              </span>
              <Button size="small" icon="last" onClick={() => stepTo(null)}>Back to the game</Button>
            </div>
          )}
          {/* By the board as well as in the panel: that's where they're looking when they go to move. */}
          {viewing === null && coach.asking && (
            // On a phone it's only shown for what the panel doesn't say: that a move made ahead of time was called off.
            <div className={`play-back ${calledOff === plies.length ? '' : 'asked'}`}>
              <span>
                What does {moveLabel(plies.length - 1, last?.san ?? '', coach.fen)} threaten?
                {calledOff === plies.length && ' The move you made ahead of time is called off.'}
              </span>
            </div>
          )}
        </div>
      }
    >
      {outcome ? (
        <ResultCard
          outcome={outcome}
          level={level}
          levels={levels}
          plies={plies}
          setPlies={coach.setPlies}
          setUp={coach.fen !== null}
          userColor={userColor}
          assistance={coach.assistance}
          recorded={coach.recorded}
          threats={coach.threatTally}
          canReview={coach.canReview}
          onReview={actions.openReview}
          onRematch={() => rematch(false)}
          onSwap={canSwap ? () => rematch(true) : undefined}
          onRecordAgain={actions.recordAgain}
        />
      ) : (
        <CoachPanel
          messages={coach.messages}
          phase={phase}
          asking={coach.asking}
          level={level}
          played={plies.length}
          faced={facedLine(coach.facedMoves, plies, viewing ?? plies.length, coach.fen, level?.name ?? 'your opponent')}
          fen={coach.fen}
          greeting={plies.length - coach.setPlies < 2}
          canShowBest={!!coach.pendingRetry?.best_move}
          onTryAgain={() => actions.tryAgain(false)}
          onShowBest={() => actions.tryAgain(true)}
          onContinue={actions.continueGame}
          onRetryFailed={actions.retryFailed}
          onShowThreat={actions.showThreat}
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
        start={startOf(coach.fen)}
        onSelect={(index) => stepTo(index + 1)}
      />
      <div className="move-nav" role="group" aria-label="The game">
        {voiceAvailable && coach.coached && (
          <button
            onClick={() => actions.setVoice(!coach.voice)} aria-pressed={coach.voice}
            title={coach.voice ? 'The coach is reading comments aloud' : 'Have the coach read comments aloud'}
          >
            <Icon name={coach.voice ? 'sound' : 'mute'} /> Voice
          </button>
        )}
        {!outcome && coach.coached && (
          <button onClick={actions.takeBack} disabled={!coach.canTakeBack} title="Take back your last move">
            <Icon name="back" /> Take back
          </button>
        )}
        {!outcome && (
          <AskTwice
            key={`draw ${coach.id}`} label="Draw" sure="Offer a draw?" onSure={actions.offerDraw} disabled={!coach.canOfferDraw}
            title={coach.canOfferDraw ? 'Offer a draw' : 'You can offer a draw on your move, but not again straight after one is turned down'}
          />
        )}
        {!outcome && <AskTwice key={`resign ${coach.id}`} icon="flag" label="Resign" sure="Really resign?" onSure={actions.resign} title="Give up this game" />}
      </div>
      {canPlayHere && (
        <Button variant={outcome ? 'plain' : 'primary'} onClick={() => playFromHere()} title="Take back everything after this position and play on">
          Play from here
        </Button>
      )}
    </BoardStage>
  )
}

/** Something that can end the game, asked twice: there's no taking it back. */
function AskTwice({ icon, label, sure, title, disabled = false, onSure }: {
  icon?: IconName
  label: string
  sure: string
  title: string
  disabled?: boolean
  onSure: () => void
}) {
  const [asking, setAsking] = useState(false)
  useEffect(() => {
    if (!asking) return
    const timer = setTimeout(() => setAsking(false), 4000)
    return () => clearTimeout(timer)
  }, [asking])
  return (
    <button
      className={asking && !disabled ? 'play-sure' : ''} title={title} disabled={disabled}
      onClick={() => {
        setAsking(!asking)
        if (asking) onSure()
      }}
    >
      {icon && <Icon name={icon} />} {asking && !disabled ? sure : label}
    </button>
  )
}
