import { Link } from '../../router'
import { sans } from '../../board/game'
import type { Walk } from '../../board/walk'
import { Walkthrough } from '../../board/Walkthrough'
import { Button, Callout, Chip, Icon } from '../../ui'
import type { FullPuzzle, Recorded } from './api'
import type { Solver } from './usePuzzle'

const PRAISE = ['Got it.', 'That’s the one.', 'Nicely spotted.', 'Exactly right.', 'Well found.']
const PIECES: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }

/** The puzzle's text and buttons, beside the board. `known`: the themes being practised, so the first hint, which
 * would only name one of them, is skipped. */
export function PuzzlePanel({ puzzle, solver, recorded, known = [], number, walk, next }: {
  puzzle: FullPuzzle
  solver: Solver
  /** Why the solution works, for when it's over. undefined: the engine is still on it. null: it couldn't be had. */
  walk?: Walk | null
  /** What the answer did to the rating, once the server has said. */
  recorded: Recorded | null
  known?: string[]
  /** Which one of the session it is: only to vary the words. */
  number: number
  next: { label: string; go: () => void; busy: boolean }
}) {
  const { status, verdict, hint, solved, hinted, answer } = solver
  const done = status === 'done'
  const side = puzzle.side === 'white' ? 'White' : 'Black'
  // After the first move the idea is out, so the next hint starts with the piece.
  const firstHint = answer > 0 || known.includes(puzzle.about) ? 2 : 1
  return (
    <>
      <div className="tactics-task">
        <span className={`tactics-side ${puzzle.side}`} aria-hidden />
        <div>
          <strong>{!done ? 'Find the best move' : solved ? 'Solved' : 'There it is'}</strong>
          <span className="muted">
            {done ? `Puzzle rating ${puzzle.rating}` : `${side} to play${answer > 0 ? `, move ${answer + 1}` : ''}`}
            {puzzle.again && !done && answer === 0 && ', one you missed before'}
          </span>
        </div>
      </div>

      <div className="tactics-say" aria-live="polite">
        {done ? (
          <Done puzzle={puzzle} solver={solver} recorded={recorded} walk={walk} praise={PRAISE[number % PRAISE.length]} />
        ) : verdict?.text && (status === 'refused' || status === 'solving' || status === 'replying') ? (
          <Callout
            tone={verdict.result === 'wrong' ? 'bad' : verdict.result === 'right' ? 'good' : 'info'}
            title={{ wrong: 'Have another go', close: 'Nearly', right: 'Yes', unchecked: 'I couldn’t check that move' }[verdict.result]}
          >
            {verdict.text}
            {verdict.result === 'right' && ' The puzzle carries on from its own move.'}
          </Callout>
        ) : answer > 0 && status !== 'showing' && !hint ? (
          <p className="tactics-carry-on"><Icon name="check" /> That’s right. Now finish it off.</p>
        ) : null}
        {!done && hint > 0 && <Hint puzzle={puzzle} solver={solver} idea={answer === 0 && firstHint === 1} />}
        {!done && solved === false && hint < 3 && status !== 'showing' && (
          <p className="muted tactics-counted">It’s down as a miss, but find it anyway: that’s how it sticks.</p>
        )}
      </div>

      <div className={`tactics-buttons ${done ? 'after' : ''}`}>
        {done ? (
          <Button variant="primary" size="large" onClick={next.go} disabled={next.busy}>
            {next.busy ? 'Getting the next one…' : next.label}
          </Button>
        ) : (
          <>
            <Button icon="bulb" onClick={() => solver.giveHint(firstHint)} disabled={status !== 'solving' || hint >= 3}>
              {hint === 0 ? 'Hint' : hint === 1 ? 'Show the piece' : 'Show the move'}
            </Button>
            <Button icon="eye" onClick={solver.showSolution} disabled={status !== 'solving' && status !== 'refused'}>
              Show the solution
            </Button>
          </>
        )}
      </div>
      {!done && !hinted && solved === null && (
        <p className="muted tactics-rule">
          Your first answer is the one that counts.{puzzle.again ? '' : ' A hint makes it half a solve.'}
        </p>
      )}
    </>
  )
}

function Hint({ puzzle, solver, idea }: { puzzle: FullPuzzle; solver: Solver; idea: boolean }) {
  const { hint, board } = solver
  const from = board.highlight
  const piece = from && board.game.get(from as Parameters<typeof board.game.get>[0])
  const move = hint === 3 ? sans(puzzle.moves, puzzle.fen).at(solver.answer * 2 + 1) : null
  return (
    <div className="tactics-hint">
      <Icon name="bulb" />
      <div>
        {idea && <p>{puzzle.idea}</p>}
        {hint === 2 && piece && <p>Look at your {PIECES[piece.type]} on {from}.</p>}
        {move && <p>Play <strong>{move}</strong>.</p>}
      </div>
    </div>
  )
}

function Done({ puzzle, solver, recorded, walk, praise }: {
  puzzle: FullPuzzle
  solver: Solver
  recorded: Recorded | null
  walk?: Walk | null
  praise: string
}) {
  const { solved, hinted } = solver
  const title = !solved ? 'Now you know this one' : hinted ? 'Got there with a hint' : praise
  // What the moves below say in the same words isn't said twice.
  const story = puzzle.story.filter((line) => !walk?.steps.some((step) => step.text.includes(line)))
  return (
    <>
      <Callout tone={solved && !hinted ? 'good' : 'accent'} title={title}>
        {story.map((line) => <p key={line}>{line}</p>)}
      </Callout>
      {walk ? (
        <Walkthrough
          walk={walk} showing={{ ply: solver.shown - 1, aside: solver.aside }}
          onStep={(step) => solver.look(step.ply + 1)} onAside={(aside) => solver.look(aside.at, aside)}
        />
      ) : (
        <Line puzzle={puzzle} solver={solver} />
      )}
      {walk === undefined && <p className="muted walk-wait">Working out why it works…</p>}
      <div className="tactics-chips">
        {puzzle.themes.slice(0, 4).map((t) => (
          <Link key={t.tag} to={`/tactics/theme/${t.tag}`} title={`Practise: ${t.name}`}><Chip>{t.name}</Chip></Link>
        ))}
      </div>
      {recorded?.back_in && <p className="muted tactics-counted">This one comes back tomorrow, so you can get it then.</p>}
    </>
  )
}

/** The moves of the solution, to step through: all there is until the engine has said why they work. */
function Line({ puzzle, solver }: { puzzle: FullPuzzle; solver: Solver }) {
  // Before the first move the line starts with the opponent's.
  const [, , , , , full] = puzzle.fen.split(' ')
  const first = Number(full)
  const opponentIsWhite = puzzle.side === 'black'
  return (
    <div className="tactics-line" role="group" aria-label="The moves">
      {sans(puzzle.moves, puzzle.fen).map((san, i) => {
        const white = opponentIsWhite === (i % 2 === 0)
        const number = first + Math.floor((i + (opponentIsWhite ? 0 : 1)) / 2)
        return (
          <span key={i}>
            {(white || i === 0) && <span className="muted">{number}{white ? '.' : '…'}</span>}
            <button
              type="button" className={`move ${solver.shown === i + 1 ? 'current' : ''}`} onClick={() => solver.look(i + 1)}
              aria-label={`Show the board after ${san}`}
            >
              {san}
            </button>
          </span>
        )
      })}
    </div>
  )
}
