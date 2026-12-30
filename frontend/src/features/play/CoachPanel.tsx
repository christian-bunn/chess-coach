import { useEffect, useRef, type ReactNode } from 'react'
import type { Level } from '../../api'
import { moveLabel } from '../../board/game'
import { GRADE_META } from '../../board/grades'
import { MoveRefText } from '../../board/MoveRefText'
import type { MoveRef } from '../../board/moveRefs'
import { Button, Icon, type IconName } from '../../ui'
import { asBot } from './api'
import { BotAvatar } from './BotAvatar'
import type { CoachMessage, Phase } from './useCoachGame'

interface CoachPanelProps {
  messages: CoachMessage[]
  phase: Phase
  level: Level | null
  /** How many moves have been played, to tell a comment on this move from an old one. */
  played: number
  /** Where the game began, if it was from a position that was set up. */
  fen: string | null
  /** Where the opponent's move came from, when it's answering as the student's own opponents did. */
  faced: string | null
  /** The game has only just begun, so the opponent says hello. */
  greeting: boolean
  canShowBest: boolean
  onTryAgain: () => void
  onShowBest: () => void
  onContinue: () => void
  onRetryFailed: () => void
  /** The coach is asking what the opponent's move threatens, and hasn't had an answer. */
  asking: boolean
  /** Be shown the threat it's asking about. */
  onShowThreat: () => void
  /** Hint: the idea behind the best move. */
  canIdea: boolean
  onIdea: () => void
  /** Show piece, then Show move. `pieceStep`: 0 nothing shown yet, 1 the piece is shown, 2 both. */
  canPiece: boolean
  pieceStep: number
  onPiece: () => void
  /** The review of the game so far. */
  canReview: boolean
  onReview: () => void
  /** Hints and retries are for coached games only. */
  coached: boolean
  /** Show a move mentioned in a message on the board (null: back to the game). */
  onPreview: (move: MoveRef | null) => void
}

const HINTS: Record<number, { title: string; icon: IconName }> = {
  1: { title: 'Hint', icon: 'bulb' },
  2: { title: 'Which piece', icon: 'eye' },
  3: { title: 'The move', icon: 'forward' },
}

/** Beside a game in progress: who it's against, what the coach has to say (the newest first and biggest), and hints. */
export function CoachPanel(props: CoachPanelProps) {
  const { messages, phase, asking, level, played, fen, faced, greeting, coached, onPreview } = props
  const newest = messages.at(-1)
  const older = messages.slice(0, -1).reverse()
  const bot = asBot(level)
  const status =
    phase === 'bot' ? 'Thinking…' : phase === 'grading' ? (coached ? 'Waiting while the coach looks at your move' : 'Your move is being graded')
      : phase === 'decision' ? 'Waiting for you to decide' : phase === 'error' ? 'Waiting' : 'Your move'
  // A button still holding the focus from the last turn would let Enter or Space answer the coach's question by
  // accident (a hint shows the threat), so nothing has it when one comes up. (Tab still gets to "Show me".)
  const panel = useRef<HTMLElement>(null)
  useEffect(() => {
    const held = document.activeElement
    if (asking && held instanceof HTMLElement && panel.current?.contains(held)) held.blur()
  }, [asking])
  return (
    <section className="play-coach" aria-label="Coach" ref={panel}>
      <div className="play-opponent">
        {bot && <BotAvatar bot={bot} size={42} mood={phase === 'bot' ? 'thinking' : 'calm'} />}
        <div>
          <strong>{level?.name}</strong> <span className="muted">{level?.elo}</span>
          <p className={phase === 'user' && !greeting ? 'play-your-move' : ''}>{greeting && bot ? `“${bot.greeting}”` : status}</p>
        </div>
      </div>
      {faced && <p className="play-note">{faced}</p>}
      <div className="play-feed">
        <div aria-live="polite">
          {newest && (
            <Message
              key={newest.id} message={newest} fen={fen} onPreview={onPreview}
              // A comment from a few moves back has had its moment.
              look={newest.context && played - newest.context.length > 3 ? 'past' : 'newest'}
            >
              {phase === 'decision' && <Decision {...props} />}
              {asking && <div className="play-actions"><Button onClick={props.onShowThreat}>Show me</Button></div>}
              {phase === 'error' && (
                <div className="play-actions"><Button variant="primary" icon="refresh" onClick={props.onRetryFailed}>Try again</Button></div>
              )}
            </Message>
          )}
        </div>
        {older.length > 0 && (
          <div className="play-older" aria-label="Earlier">
            {older.map((m) => <Message key={m.id} message={m} fen={fen} look="past" onPreview={onPreview} />)}
          </div>
        )}
      </div>
      {coached && (
        <div className="play-hints">
          <Button icon="bulb" onClick={props.onIdea} disabled={!props.canIdea} title="A nudge towards the idea, without giving the move away">
            Hint
          </Button>
          <Button
            icon={props.pieceStep === 0 ? 'eye' : 'forward'} onClick={props.onPiece} disabled={!props.canPiece}
            title={props.pieceStep === 0 ? 'Highlight the piece to move' : 'Show where the piece goes'}
          >
            {props.pieceStep === 0 ? 'Show piece' : 'Show move'}
          </Button>
          <Button icon="chart" onClick={props.onReview} disabled={!props.canReview} title="Accuracy, grades and key moments so far">
            Review
          </Button>
        </div>
      )}
    </section>
  )
}

/** The coach has offered to take a move back. */
function Decision({ canShowBest, onTryAgain, onShowBest, onContinue }: CoachPanelProps) {
  const row = useRef<HTMLDivElement>(null)
  // Focused, so Enter means "try again".
  useEffect(() => row.current?.querySelector('button')?.focus({ preventScroll: true }), [])
  return (
    <div className="play-actions" ref={row}>
      <Button variant="primary" onClick={onTryAgain}>Try again</Button>
      {canShowBest && <Button onClick={onShowBest}>Show me</Button>}
      <Button onClick={onContinue}>Keep my move</Button>
    </div>
  )
}

function Message({ message, fen, look, onPreview, children }: {
  message: CoachMessage
  fen: string | null
  /** The newest message stands out; the ones before it are there to look back at. */
  look: 'newest' | 'past'
  onPreview: CoachPanelProps['onPreview']
  children?: ReactNode
}) {
  const { grade, kind } = message
  const meta = kind === 'grade' && grade ? GRADE_META[grade.classification] : null
  const hint = kind === 'hint' ? HINTS[message.hintLevel ?? 1] : null
  return (
    <article className={`play-message ${kind} ${look}`}>
      {meta && grade && (
        <header>
          <span className="badge" style={{ background: meta.color }}>{meta.symbol}</span>
          <strong>{moveLabel(grade.ply - 1, grade.san, fen)}</strong>
          <span className="muted">{message.opponent ? `${meta.label} by your opponent` : meta.label}</span>
        </header>
      )}
      {kind === 'threat' && <header><Icon name="eye" /><strong>Threat check</strong></header>}
      {hint && <header><Icon name={hint.icon} /><strong>{hint.title}</strong></header>}
      <p>
        {message.prefix}
        <MoveRefText text={message.text} context={message.context} fen={fen} onPreview={onPreview} />
        {message.loading && <span className="typing" aria-label="Coach is thinking" />}
      </p>
      {children}
    </article>
  )
}
