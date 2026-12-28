import { Button, Failed, Icon } from '../ui'
import type { GameReport } from './report'

interface StoryProps {
  report: GameReport | string | null
  onRetry: () => void
  /** Show a move on the board, with the engine's better one if there was one. */
  onShow: (ply: number, withBest: boolean) => void
}

/** What the game came down to: the move that decided it, and the one thing to work on. */
export function Story({ report, onRetry, onShow }: StoryProps) {
  if (typeof report === 'string') return <Failed error={report} onRetry={onRetry} />
  if (!report) return <p className="muted" role="status">Working out what decided it…</p>
  const { focus, turning_point: turn } = report
  // A mistake with no cause that shows on the board has nothing to practise it on: only the move itself to look at.
  const quiet = focus.id === 'quiet' && focus.ply !== null
  return (
    <section className="rev-story" aria-label="The story of the game">
      {turn && (
        <button type="button" className="rev-turn" onClick={() => onShow(turn.ply, turn.by === 'you')} title="Show it on the board">
          <Icon name="bolt" />
          <span>{turn.text}</span>
          <Icon name="eye" />
        </button>
      )}
      <div className={`rev-focus ${focus.id === 'clean' ? 'clean' : ''}`}>
        <span className="rev-kicker">{focus.id === 'clean' ? 'Well played' : 'One thing to work on'}</span>
        <h3>{focus.title}</h3>
        <p>{focus.text}</p>
        <p className="muted">{focus.advice}</p>
        <div className="rev-buttons">
          {!quiet && (
            <Button icon="target" to={focus.practice}>
              {focus.id === 'clean' ? 'Do some tactics' : focus.practice.startsWith('/play') ? 'Play a slower game' : 'Practise this'}
            </Button>
          )}
          {focus.ply !== null && (
            <Button icon="eye" onClick={() => onShow(focus.ply!, true)}>Show me</Button>
          )}
        </div>
      </div>
    </section>
  )
}
