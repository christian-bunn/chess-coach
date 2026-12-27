import { useEffect, useRef } from 'react'
import type { Level } from '../../api'
import type { Ply, Side } from '../../board/game'
import { accuracy, sideGrades } from '../../review/review'
import { Button, Chip, Icon } from '../../ui'
import { asBot, type RecordedGame } from './api'
import { BotAvatar } from './BotAvatar'
import type { Assistance, Outcome } from './useCoachGame'

interface ResultCardProps {
  outcome: Outcome
  level: Level | null
  levels: Level[]
  plies: Ply[]
  setPlies: number
  /** It began from a position that was set up. */
  setUp: boolean
  userColor: Side
  assistance: Assistance
  recorded: RecordedGame | 'sending' | 'failed' | null
  /** The threats the game asked about, and how many were spotted at the first try. */
  threats: { asked: number; spotted: number }
  canReview: boolean
  onReview: () => void
  onRematch: () => void
  /** The same again with the other colour. Left out where the position decides who has which. */
  onSwap?: () => void
  onRecordAgain: () => void
}

function headline(outcome: Outcome, level: Level | null): string {
  if (outcome.result === 'draw') return "It's a draw"
  return outcome.result === 'win' ? 'You won' : `${level?.name ?? 'Your opponent'} won`
}

/** How the game went, and what to do next. */
export function ResultCard({
  outcome, level, levels, plies, setPlies, setUp, userColor, assistance, recorded, threats, canReview, onReview, onRematch,
  onSwap, onRecordAgain,
}: ResultCardProps) {
  const buttons = useRef<HTMLDivElement>(null)
  useEffect(() => buttons.current?.querySelector('button')?.focus({ preventScroll: true }), [])

  const bot = asBot(level)
  const { result } = outcome
  const says = bot && (result === 'win' ? bot.on_loss : result === 'loss' ? bot.on_win : bot.on_draw)
  const mine = accuracy(sideGrades({ plies: plies.slice(setPlies), evals: [], userColor, result: null }, true))
  const done = recorded !== null && typeof recorded === 'object' ? recorded : null
  const change = done?.rated ? done.after - done.before : null
  const next = done && levels.find((l) => l.id === done.suggested.id)
  const newOpponent = next && next.id !== level?.id ? next : null
  return (
    <section className={`play-result ${result}`} aria-label="The result">
      <div className="play-result-head">
        {bot && <BotAvatar bot={bot} size={64} mood={result === 'win' ? 'sad' : result === 'loss' ? 'happy' : 'calm'} />}
        <div>
          <h2>{headline(outcome, level)}</h2>
          <p className="muted">{outcome.how}</p>
        </div>
      </div>
      {says && <p className="play-says">“{says}”</p>}

      {(mine !== null || change !== null) && (
        <dl className="play-facts">
          {mine !== null && <div><dt>Your accuracy</dt><dd>{Math.round(mine)}%</dd></div>}
          {done && change !== null && (
            <div>
              <dt>Your rating</dt>
              <dd>
                {done.after}
                <Chip tone={change > 0 ? 'good' : change < 0 ? 'bad' : 'plain'}>{change > 0 ? `+${change}` : change < 0 ? `−${-change}` : 'no change'}</Chip>
              </dd>
            </div>
          )}
        </dl>
      )}
      {threats.asked > 0 && (
        <p title="Found at the first try, when the coach asked">
          {threats.asked > 1 ? `You spotted ${threats.spotted} of ${threats.asked} threats.`
            : threats.spotted ? 'The coach asked about one threat, and you spotted it.' : 'The coach asked about one threat, and you missed it.'}
        </p>
      )}
      <p className="play-note" role="status">
        {recorded === 'failed' ? "This game's result couldn't be saved."
          : !done ? 'Saving the game…'
            : !done.recorded ? 'Too short to count as a game, so it isn\'t kept.'
              : done.rated ? 'Kept with your games.'
                : setUp ? "Kept with your games. From a set position, so it doesn't count towards your rating."
                  : assistance === 'coached' ? "Kept with your games. Coached games don't change your rating."
                    : "Kept with your games. A set position doesn't change your rating."}
      </p>
      {recorded === 'failed' && <Button size="small" icon="refresh" onClick={onRecordAgain}>Save it again</Button>}

      <div className="play-after" ref={buttons}>
        {canReview && <Button variant="primary" size="large" icon="chart" onClick={onReview}>Review the game</Button>}
        <Button size="large" icon="refresh" onClick={onRematch} title={setPlies || setUp ? 'The same position again' : 'The same opponent and the same colour'}>
          Rematch
        </Button>
        {onSwap && <Button size="large" icon="flip" onClick={onSwap} title={`The same opponent, with you as ${userColor === 'white' ? 'Black' : 'White'}`}>Swap colours</Button>}
        <Button size="large" className={onSwap ? 'play-after-wide' : ''} to={newOpponent ? `/play/new?bot=${newOpponent.id}` : '/play/new'}>New opponent</Button>
      </div>
      {newOpponent && (
        <p className="play-next">
          <Icon name="bolt" /> <span><strong>Next: {newOpponent.name} ({newOpponent.elo}).</strong> {done!.suggested.reason}</span>
        </p>
      )}
    </section>
  )
}
