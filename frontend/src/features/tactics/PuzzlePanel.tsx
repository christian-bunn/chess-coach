import { useEffect, useState } from 'react'
import { Link, useRoute } from '../../router'
import { sans } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { StepButton } from '../../board/StepButtons'
import type { Walk } from '../../board/walk'
import { Walkthrough } from '../../board/Walkthrough'
import { useApp } from '../../state'
import { Button, Callout, Chip, Icon } from '../../ui'
import { copyText } from '../../ui/share'
import type { FullPuzzle, Recorded } from './api'
import { EnteredLine, EntryPanel, Foreseen } from './Calculate'
import type { Solver } from './usePuzzle'

const PRAISE = ['Got it.', 'That’s the one.', 'Nicely spotted.', 'Exactly right.', 'Well found.']
const PIECES: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }

/** Where the hints start: with the idea, or with the piece once the first move has given the idea away or when it's one
 * of the themes being practised (`known`), where naming it would say nothing. */
export const firstHint = (puzzle: FullPuzzle, solver: Solver, known: string[]) =>
  (solver.answer > 0 || known.includes(puzzle.about) ? 2 : 1)

/** The puzzle's text and buttons, beside the board. `hintFrom`: see firstHint. */
export function PuzzlePanel({ puzzle, solver, recorded, hintFrom, number, walk, typed = '', next, onStep }: {
  puzzle: FullPuzzle
  solver: Solver
  /** Why the solution works, for when it's over. undefined: the engine is still on it. null: it couldn't be had. */
  walk?: Walk | null
  /** What the answer did to the rating, once the server has said. */
  recorded: Recorded | null
  hintFrom: number
  /** Which one of the session it is: only to vary the words. */
  number: number
  /** The square being typed, while a line is entered. */
  typed?: string
  next: { label: string; go: () => void; busy: boolean }
  /** Show the board after this many of the moves. With it, a move back and a move on are among the buttons on a
   * phone, where the row of them under the board has made way (tactics.css). */
  onStep?: (to: number) => void
}) {
  const { status, verdict, hint, solved, hinted, answer, retried, slipped, lookingBack, entry, playing, note } = solver
  const done = status === 'done'
  const side = puzzle.side === 'white' ? 'White' : 'Black'
  // Solved: the head says so in green, with a tick where the side to move was.
  const solvedIt = done && !!(retried ? !slipped : solved)
  return (
    <>
      <div className={`tactics-task ${solvedIt ? 'solved' : ''}`}>
        {solvedIt
          ? <span className="tactics-side solved" aria-hidden><Icon name="check" size={20} /></span>
          : <span className={`tactics-side ${puzzle.side}`} aria-hidden />}
        <div>
          <strong>{!done ? (entry ? 'Find the whole line' : 'Find the best move') : solvedIt ? 'Solved' : 'There it is'}</strong>
          <span className="muted">
            {done ? `Puzzle rating ${puzzle.rating}` : `${side} to play${answer > 0 ? `, move ${answer + 1}` : ''}`}
            {!retried && !done && answer === 0 && (puzzle.again ? ', one you missed before' : puzzle.seen && ', one you’ve done before')}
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
            {solver.showReply && !solver.aside && (
              <Button size="small" icon="eye" onClick={solver.showReply}>Show me</Button>
            )}
          </Callout>
        ) : note && !hint ? (
          note.unforeseen
            ? <Callout tone="info" title="Not the reply you expected">{note.text} Carry on from here, one move at a time.</Callout>
            : <p className="tactics-carry-on"><Icon name="check" /> {note.text}</p>
        ) : answer > 0 && status !== 'showing' && !playing && !hint ? (
          <p className="tactics-carry-on"><Icon name="check" /> That’s right. Now finish it off.</p>
        ) : null}
        {lookingBack && <LookingBack solver={solver} />}
        {entry && !lookingBack && <EntryPanel puzzle={puzzle} entry={entry} typed={typed} />}
        {playing && <EnteredLine puzzle={puzzle} {...playing} wrong={status === 'refused' && verdict?.result === 'wrong'} />}
        {!done && hint > 0 && !lookingBack && <Hint puzzle={puzzle} solver={solver} idea={answer === 0 && hintFrom === 1} />}
        {!done && retried && status !== 'showing' && (
          <p className="muted tactics-counted">This go is for practice. Your first answer still stands.</p>
        )}
        {!done && !retried && solved === false && hint < 3 && status !== 'showing' && (
          <p className="muted tactics-counted">It’s down as a miss, but find it anyway: that’s how it sticks.</p>
        )}
      </div>

      <div className={`tactics-buttons ${done ? 'after' : ''}`}>
        {onStep && (
          <span className="tactics-steps" role="group" aria-label="Step through the moves">
            <StepButton icon="left" label="Previous move" onClick={() => onStep(solver.shown - 1)} disabled={solver.shown <= 0} />
            <StepButton icon="right" label="Next move" onClick={() => onStep(solver.shown + 1)} disabled={solver.shown >= solver.reach} />
          </span>
        )}
        {done ? (
          <>
            <Button variant="primary" size="large" onClick={next.go} disabled={next.busy}>
              {next.busy ? 'Getting the next one…' : next.label}
            </Button>
            <Button size="large" icon="refresh" title="Solve it again (R)" aria-label="Try it again" onClick={solver.retry} disabled={next.busy}>
              <span className="tactics-word">Try it again</span>
            </Button>
          </>
        ) : (
          <>
            <Button icon="bulb" title={entry ? 'A hint. It’s one move at a time from there' : 'A hint (H)'} onClick={() => solver.giveHint(hintFrom)} disabled={status !== 'solving' || hint >= 3}>
              {hint === 0 ? 'Hint' : <Words short={hint === 1 ? 'The piece' : 'The move'}>{hint === 1 ? 'Show the piece' : 'Show the move'}</Words>}
            </Button>
            {status === 'showing' ? (
              <Button icon="last" title="Skip to the end (Enter)" onClick={solver.skip}><Words short="Skip">Skip to the end</Words></Button>
            ) : (
              <Button icon="eye" title="Show the solution (S)" onClick={solver.showSolution} disabled={status !== 'solving' && status !== 'refused'}>
                <Words short="Solution">Show the solution</Words>
              </Button>
            )}
          </>
        )}
      </div>
      {!done && !hinted && solved === null && (
        <p className="muted tactics-rule">
          Your first answer is the one that counts.{puzzle.seen ? '' : ' A hint makes it half a solve.'}
          {entry && ' Only your own moves count for it, not the replies you expect.'}
        </p>
      )}
    </>
  )
}

/** What a button says, and the short way of saying it where the buttons share one row on a phone (tactics.css). */
function Words({ short, children }: { short: string; children: string }) {
  return (
    <>
      <span className="tactics-word">{children}</span>
      <span className="tactics-short">{short}</span>
    </>
  )
}

/** What to do about a board that isn't at the position to play from. */
export function LookingBack({ solver }: { solver: Solver }) {
  return (
    <p className="muted tactics-looking" role="status">
      <Icon name="back" />
      {solver.aside ? 'That’s what happens. Press → or tap the board to get back to the puzzle.' : 'Looking back. Press → or tap the board to carry on.'}
    </p>
  )
}

/** "14 s", or "1 min 5 s". */
export function timeTaken(seconds: number): string {
  const whole = Math.max(1, Math.round(seconds))
  if (whole < 60) return `${whole} s`
  const minutes = Math.floor(whole / 60)
  if (minutes >= 60) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`
  return `${minutes} min${whole % 60 ? ` ${whole % 60} s` : ''}`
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
  const { solved, hinted, seconds, retried, slipped } = solver
  const { playFrom } = useApp()
  const { path, query } = useRoute()
  const position = solver.board.game
  const second = slipped ? 'One more go might do it' : solved && !hinted ? 'Got it again' : 'Got it this time'
  const title = retried ? second : !solved ? 'Now you know this one' : hinted ? 'Got there with a hint' : praise
  // They finished with a different move from the puzzle's, and it's on the board.
  const ownMove = !solver.aside && solver.at > solver.shown
  // What the moves below say in the same words isn't said twice.
  const story = puzzle.story.filter((line) => !walk?.steps.some((step) => step.text.includes(line)))
  return (
    <>
      <Callout tone={(retried ? !slipped : solved && !hinted) ? 'good' : 'accent'} title={title}>
        {!retried && solved && seconds !== null && <p className="muted">Solved in {timeTaken(seconds)}.</p>}
        <Foreseen solver={solver} />
        {story.map((line) => <p key={line}>{line}</p>)}
      </Callout>
      {walk ? (
        <Walkthrough
          walk={walk} showing={{ ply: ownMove ? null : solver.shown - 1, aside: solver.aside }}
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
      <div className="tactics-more">
        <Button
          size="small" icon="search"
          to={analyseAddress({ fen: puzzle.fen, moves: puzzle.moves, at: solver.shown, side: puzzle.side })}
        >
          Analyse this
        </Button>
        {!position.isGameOver() && (
          <Button
            size="small" icon="pawn" title="Play the position on the board against a bot"
            onClick={() => playFrom({
              // Whatever is on the board: the solution as far as it's been stepped through, or another line from it.
              fen: puzzle.fen, moves: position.history({ verbose: true }).map((m) => m.lan), side: puzzle.side, name: 'puzzle',
              back: `${path}${query.size ? `?${query}` : ''}`,
            })}
          >
            Play on from here
          </Button>
        )}
        <CopyPosition fen={solver.board.game.fen()} />
      </div>
      {recorded?.back_in && <p className="muted tactics-counted">This one comes back tomorrow, so you can get it then.</p>}
    </>
  )
}

/** Copies the position on the board (its FEN), and says so for a moment. */
function CopyPosition({ fen }: { fen: string }) {
  const [said, setSaid] = useState<'Copied' | 'Couldn’t copy' | null>(null)
  useEffect(() => {
    if (!said) return
    const timer = setTimeout(() => setSaid(null), 1600)
    return () => clearTimeout(timer)
  }, [said])
  return (
    <Button size="small" icon={said === 'Copied' ? 'check' : 'copy'} onClick={() => void copyText(fen).then((ok) => setSaid(ok ? 'Copied' : 'Couldn’t copy'))}>
      <span aria-live="polite">{said ?? 'Copy position'}</span>
    </Button>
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
              type="button" className={`move ${solver.shown === i + 1 && solver.at === solver.shown ? 'current' : ''}`} onClick={() => solver.look(i + 1)}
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
