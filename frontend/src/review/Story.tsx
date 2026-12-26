import type { ReviewSnapshot } from '../board/game'
import { Button, Failed, Icon, ProgressBar, Stat } from '../ui'
import type { GameReport, PhaseName } from './report'

const PHASES: { id: PhaseName; label: string }[] = [
  { id: 'opening', label: 'Opening' },
  { id: 'middlegame', label: 'Middlegame' },
  { id: 'endgame', label: 'Endgame' },
]
const percent = (value: number | null) => (value === null ? '–' : `${Math.round(value)}%`)

interface StoryProps {
  review: ReviewSnapshot
  report: GameReport | string | null
  onRetry: () => void
  /** Show a move on the board, with the engine's better one if there was one. */
  onShow: (ply: number, withBest: boolean) => void
}

/** The game in short: how it ended, how well each part went, the move that decided it, and what to work on. */
export function Story({ review, report, onRetry, onShow }: StoryProps) {
  if (typeof report === 'string') return <Failed error={report} onRetry={onRetry} />
  const focus = report?.focus
  const turn = report?.turning_point
  // A mistake with no cause that shows on the board has nothing to practise it on: only the move itself to look at.
  const quiet = focus?.id === 'quiet' && focus.ply !== null
  return (
    <section className="rev-story" aria-label="The story of the game" aria-busy={!report}>
      {review.result && <h2>{review.result}</h2>}
      <div className="rev-accuracy">
        <Stat label="Your accuracy" value={percent(report?.accuracy ?? null)} />
        <Stat label="Your opponent's" value={percent(report?.opponent_accuracy ?? null)} />
        <dl className="rev-phases" aria-label="Your accuracy in each part of the game">
          {PHASES.map(({ id, label }) => {
            const accuracy = report?.phases[id].accuracy ?? null
            return (
              <div key={id}>
                <dt>{label} <b>{percent(accuracy)}</b></dt>
                <dd><ProgressBar value={(accuracy ?? 0) / 100} label={`${label} accuracy`} /></dd>
              </div>
            )
          })}
        </dl>
      </div>
      {!report && <p className="muted" role="status">Working out what decided it…</p>}
      {turn && (
        <button type="button" className="rev-turn" onClick={() => onShow(turn.ply, turn.by === 'you')} title="Show it on the board">
          <Icon name="bolt" />
          <span>{turn.text}</span>
          <Icon name="eye" />
        </button>
      )}
      {focus && (
        <div className={`rev-focus ${focus.id === 'clean' ? 'clean' : ''}`}>
          <span className="rev-kicker">{focus.id === 'clean' ? 'Well played' : 'One thing to work on'}</span>
          <h3>{focus.title}</h3>
          <p>{focus.text}</p>
          <p className="muted">{focus.advice}</p>
          <div className="rev-buttons">
            {!quiet && (
              <Button variant="primary" icon="target" to={focus.practice}>
                {focus.id === 'clean' ? 'Do some tactics' : focus.practice.startsWith('/play') ? 'Play a slower game' : 'Practise this'}
              </Button>
            )}
            {focus.ply !== null && (
              <Button variant={quiet ? 'primary' : 'plain'} icon="eye" onClick={() => onShow(focus.ply!, true)}>Show me</Button>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
