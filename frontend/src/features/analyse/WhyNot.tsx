import { Button, Failed } from '../../ui'
import type { LineMove } from './api'
import type { useWhyNot } from './useEngine'

/** Which position of the answer is on the board: `at` moves along the line of the move asked about, or along the
 * engine's own; and which of the sentences it's shown for, if it was one of them that was chosen. */
export interface Looking {
  line: 'asked' | 'better'
  at: number
  point?: number
}

/** The next move made is a question. */
export function Asking({ over, onCancel }: { over: boolean; onCancel: () => void }) {
  return (
    <section className="analyse-why" aria-label="Why not this move?">
      <h2>Why not…?</h2>
      <p role="status">
        {over
          ? 'The game is over here, so there’s no move to ask about. Go back a move.'
          : 'Make the move you’re wondering about, or choose one from the lists below. It isn’t added to your moves.'}
      </p>
      <div className="analyse-buttons">
        <Button size="small" variant="quiet" onClick={onCancel}>Never mind</Button>
      </div>
    </section>
  )
}

/** Why not this move: the answer, a few sentences long, with the lines it comes from. Choosing a sentence or a move
 * shows the position it's about on the board. */
export function WhyNot({ label, why, looking, onLook, known, onAdd, onAnother, onClose }: {
  /** The move asked about: "17. Qh5". */
  label: string
  why: ReturnType<typeof useWhyNot>
  looking: Looking
  onLook: (to: Looking) => void
  /** Whether the move is on the board already, as one of the moves tried. */
  known: boolean
  /** Put the move among the others, with the line that follows it or without. */
  onAdd: (withLine: boolean) => void
  onAnother: () => void
  onClose: () => void
}) {
  const { answer, error, retry } = why
  return (
    <section className="analyse-why" aria-label="Why not this move?">
      <h2>{answer ? answer.title : `Why not ${label}?`}</h2>
      {error ? <Failed error={error} onRetry={retry} /> : answer ? (
        <>
          <ul className="analyse-why-points" role="status">
            {answer.points.map((point, i) => (
              <li key={i}>
                <button
                  type="button" aria-current={looking.point === i || undefined} title="Show it on the board"
                  onClick={() => onLook({ line: point.line, at: point.at, point: i })}
                >
                  {point.text}
                </button>
              </li>
            ))}
          </ul>
          <Line title={answer.better.length ? 'What follows' : 'The engine’s line'} name="asked" moves={answer.line} looking={looking} onLook={onLook} />
          <Line title="The engine’s line" name="better" moves={answer.better} looking={looking} onLook={onLook} />
        </>
      ) : <p className="muted typing" role="status">Looking at what follows</p>}
      <div className="analyse-buttons">
        <Button size="small" icon="search" onClick={onAnother}>Ask about another</Button>
        <Button size="small" variant="quiet" icon={known ? undefined : 'plus'} onClick={() => onAdd(false)}>
          {known ? 'Go on from this move' : 'Add it to the board'}
        </Button>
        {answer && answer.line.length > 1 && (
          <Button size="small" variant="quiet" icon="plus" title="The move, and the engine’s line after it" onClick={() => onAdd(true)}>
            Add it with its line
          </Button>
        )}
        <Button size="small" variant="quiet" onClick={onClose}>Close</Button>
      </div>
    </section>
  )
}

function Line({ title, name, moves, looking, onLook }: {
  title: string
  name: Looking['line']
  moves: LineMove[]
  looking: Looking
  onLook: (to: Looking) => void
}) {
  if (moves.length === 0) return null
  return (
    <p className="analyse-why-line">
      <span className="muted">{title}:</span>
      {moves.map(({ san }, i) => (
        <button
          key={i} type="button" title="Show the board after this move" onClick={() => onLook({ line: name, at: i + 1 })}
          aria-current={looking.line === name && looking.at === i + 1 ? 'step' : undefined}
        >
          {/* Black's move needs its number only where the line starts with it. */}
          {i > 0 ? san.replace(/^\d+\.\.\./, '') : san}
        </button>
      ))}
    </p>
  )
}
