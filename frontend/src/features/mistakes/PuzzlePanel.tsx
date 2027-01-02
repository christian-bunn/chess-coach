import { useEffect, useRef, useState } from 'react'
import { api, type Classification, type Puzzle } from '../../api'
import { gameFrom, moveLabel, startOf, type Ply } from '../../board/game'
import { GRADE_META } from '../../board/grades'
import { analyseAddress } from '../../board/links'
import { MoveList } from '../../board/MoveList'
import type { MoveRef } from '../../board/moveRefs'
import { MoveRefText } from '../../board/MoveRefText'
import { Walkthrough, type WalkView } from '../../board/Walkthrough'
import { withoutAnswer } from '../../review/review'
import { fromNow } from '../../time'
import { Button, Callout, Failed, Icon } from '../../ui'
import { copyText } from '../../ui/share'
import type { usePuzzles } from './usePuzzles'

/** The game played on from a finished puzzle: its moves, and how it stands ("Your move.", "Checkmate. You win!"). */
export interface PlayOn {
  plies: Ply[]
  status: string
  opponent: string
  over: boolean
  /** The move whose position is on the board (0-based). */
  current: number
  onSelect: (index: number) => void
  /** Something didn't get through: send it again. */
  onRetry: (() => void) | null
  onStop: () => void
}

interface PuzzlePanelProps {
  puzzles: ReturnType<typeof usePuzzles>
  /** The address is a puzzle's, so it's on its way if it isn't here. */
  opening: boolean
  playOn: PlayOn | null
  /** An earlier position is on the board. */
  lookingBack: boolean
  /** The puzzle due longest ago (or back to the list if none is due). */
  onNext: () => void
  /** Ask again for the puzzle that couldn't be had. */
  onReload: () => void
  onOpen: (id: string) => void
  onClose: () => void
  onHint: () => void
  onPlayOn: () => void
  onRemoved: () => void
  /** Show a move mentioned in the text on the board (null: back to the puzzle). */
  onPreview: (move: MoveRef | null) => void
  /** The move of the explanation that's on the board, if one is. */
  view: WalkView | null
  onView: (view: WalkView | null) => void
}

const MASTERED_STREAK = 4

// What the game move was. A puzzle can also come from a decent move that missed a mate.
const GRADE_PHRASES: Partial<Record<Classification, string>> = {
  blunder: 'a blunder',
  mistake: 'a mistake',
  miss: 'a missed win',
  inaccuracy: 'an inaccuracy',
}
function gradePhrase(grade: Classification): string {
  return GRADE_PHRASES[grade] ?? 'playable, but there was something much stronger'
}

/** The opening a puzzle is from, or what there is instead of one. */
const cameFrom = (puzzle: Puzzle) => puzzle.opening ?? (puzzle.fen ? 'From a set position' : null)

export function PuzzlePanel(props: PuzzlePanelProps) {
  const { puzzles, opening, onNext, onReload, onOpen, onClose, onPreview } = props
  const { summary, list, listError, puzzle, loading, failed } = puzzles
  return (
    <section className={`puzzles ${puzzle ? '' : 'tactics-start'}`} aria-label="Puzzles from your mistakes">
      <div className="review-head">
        <h2>Learn from your mistakes</h2>
        {(puzzle || opening) && <button onClick={onClose}>All puzzles</button>}
      </div>
      {summary && summary.total > 0 && (
        <p className="muted puzzle-summary">
          {summary.due} due now · {summary.total} saved · {summary.mastered} mastered
        </p>
      )}
      <div className="review-body">
        {puzzle ? (
          <PuzzleCard key={puzzle.id} {...props} puzzle={puzzle} />
        ) : failed && opening ? (
          <Failed error={failed} onRetry={onReload} />
        ) : list === null && listError && !opening ? (
          <Failed error={listError} onRetry={puzzles.retryList} />
        ) : opening || list === null ? (
          <p className="muted">Loading…</p>
        ) : list.length === 0 ? (
          <p>
            Your mistakes, missed wins and blunders from games are saved here as puzzles, from the position before
            your move. Each one comes back the next day, then less and less often as you solve it: after 3 days, a
            week, two weeks, a month. A miss brings it back the next day.
          </p>
        ) : (
          <>
            {failed && <Failed error={failed} onRetry={onReload} />}
            {!!summary?.due && (
              <div className="moment-actions">
                <button className="primary" onClick={onNext} disabled={loading}>
                  Start the due puzzles ({summary.due})
                </button>
              </div>
            )}
            <ol className="moments puzzle-list">
              {list.map((p) => {
                const meta = GRADE_META[p.grade]
                const due = new Date(p.due).getTime() <= Date.now()
                return (
                  <li key={p.id} className={`moment puzzle-item ${due ? 'due' : ''}`}>
                    <button type="button" className="moment-head" onClick={() => onOpen(p.id)} title="Do this puzzle">
                      <span className="badge small" style={{ background: meta.color }}>
                        {meta.symbol}
                      </span>
                      <strong>{p.color === 'white' ? 'White' : 'Black'} to move</strong>
                      {cameFrom(p) && <span className="muted puzzle-from">{cameFrom(p)}</span>}
                    </button>
                    <p className="muted">
                      <MoveRefText
                        text={`In your game: ${moveLabel(p.moves.length, p.played_san, p.fen)}, ${gradePhrase(p.grade)}.`}
                        context={[...p.moves, p.played]}
                        fen={p.fen}
                        // The board faces the side to move in that puzzle.
                        onPreview={(m) => onPreview(m && { ...m, orientation: p.color })}
                      />{' '}
                      <span className="puzzle-when">
                        {due ? <strong className="due-now">Due now</strong> : `Back ${fromNow(p.due)}`}
                        {p.streak >= MASTERED_STREAK && ' · mastered'}
                      </span>
                    </p>
                  </li>
                )
              })}
            </ol>
          </>
        )}
      </div>
    </section>
  )
}

function PuzzleCard({
  puzzles, puzzle, playOn, lookingBack, onNext, onHint, onPlayOn, onRemoved, onPreview, view, onView,
}: PuzzlePanelProps & { puzzle: Puzzle }) {
  const { status, finished, attempt, hint, scheduled, why, loading, failed, canPlayOn, canHint, canShow } = puzzles
  const index = puzzle.moves.length
  // The game with the move each text is about: the one played in the game, your try, or the solution.
  const played = [...puzzle.moves, puzzle.played]
  const tried = attempt ? [...puzzle.moves, attempt.uci] : puzzle.moves
  const solution = [...puzzle.moves, puzzle.best]
  const meta = GRADE_META[puzzle.grade]
  // The comment on a try may end by naming the better move, which would give the answer away.
  const attemptText = withoutAnswer(attempt?.message ?? '')
  const schedule = scheduled
    ? scheduled.streak > 0
      ? `Next review ${fromNow(scheduled.due)}.`
      : 'This one comes back tomorrow.'
    : null
  const next = (
    <button className={!playOn || playOn.over ? 'primary' : ''} onClick={onNext} disabled={loading}>
      {loading ? 'Getting the next one…' : 'Next puzzle'}
    </button>
  )
  // What the game's move was. Until the puzzle is over it's the task; after that it's only where the puzzle came from.
  const inTheGame = `In your game you played ${moveLabel(index, puzzle.played_san, puzzle.fen)} here, ${gradePhrase(puzzle.grade)}.`
  // What's said about the try, or about the puzzle as it stands.
  const said = (
    <MoveRefText
      text={
        {
          thinking: lookingBack ? 'This is how the position came about. Come forward again to play your move.' : 'Your move.',
          grading: 'Checking your move…',
          right: attemptText,
          wrong: attemptText,
          close: `${attemptText} There's a stronger one, though. This try doesn't count, so have another go.`,
          shown: `The move was ${moveLabel(index, puzzle.best_san, puzzle.fen)}. It's drawn on the board.`,
          error: "I couldn't reach the engine. That try doesn't count.",
        }[status]
      }
      context={status === 'shown' ? solution : tried}
      fen={puzzle.fen}
      onPreview={onPreview}
    />
  )
  // A right answer has no title of its own: the head above it says Solved.
  const verdict = (
    { right: { tone: 'good', title: undefined }, wrong: { tone: 'bad', title: 'Not that one' }, close: { tone: 'info', title: 'Nearly' } } as const
  )[status as 'right' | 'wrong' | 'close'] as { tone: 'good' | 'bad' | 'info'; title?: string } | undefined
  return (
    <div className={`moment puzzle ${status}`}>
      {/* Once it's solved the head says so, in green with a tick. The mark of the game's move (a red cross, for a
          missed win) would read as the answer being wrong, so it's there only while that move is what's being said. */}
      <div className="moment-head">
        {status === 'right' ? (
          <span className="badge small puzzle-tick" aria-hidden><Icon name="check" size={13} /></span>
        ) : (
          !finished && <span className="badge small" style={{ background: meta.color }}>{meta.symbol}</span>
        )}
        <strong>{status === 'right' ? 'Solved' : status === 'shown' ? 'Here’s the move' : `${puzzle.color === 'white' ? 'White' : 'Black'} to move`}</strong>
        {cameFrom(puzzle) && <span className="muted">· {cameFrom(puzzle)}</span>}
      </div>
      {/* How a try went comes first, in its own colour: on a small screen it's what must be in view. */}
      {verdict && <Callout tone={verdict.tone} title={verdict.title}>{said}</Callout>}
      {!finished && (
        <p className={verdict ? 'muted' : undefined}>
          <MoveRefText text={`${inTheGame} Find a better move.`} context={played} fen={puzzle.fen} onPreview={onPreview} />
        </p>
      )}
      <div className="practice">
        {/* "Your move." says nothing the line above it hasn't: on a phone it makes way (mistakes.css). */}
        {!verdict && <p className={status === 'thinking' && !lookingBack ? 'puzzle-your-move' : undefined}>{said}</p>}
        {finished && (
          <p className="muted puzzle-was">
            <span className="badge small" style={{ background: meta.color }}>{meta.symbol}</span>
            <MoveRefText text={inTheGame} context={played} fen={puzzle.fen} onPreview={onPreview} />
          </p>
        )}
        {status === 'thinking' && (hint.text || hint.loading) && (
          <div className="puzzle-hint" aria-live="polite">
            <Icon name="bulb" />
            <p>{hint.loading ? 'Thinking of a hint…' : <MoveRefText text={hint.text} context={solution} fen={puzzle.fen} onPreview={onPreview} />}</p>
          </div>
        )}
        {finished && puzzle.comment && (
          <p className="muted">
            <MoveRefText text={`In the game: ${puzzle.comment}`} context={played} fen={puzzle.fen} onPreview={onPreview} />
          </p>
        )}
        {finished && !playOn && why && (
          <Walkthrough
            walk={why} title={`Why the engine plays ${why.steps[0]?.san ?? puzzle.best_san}`}
            showing={view ?? { ply: null, aside: null }}
            // Choosing the move that's showing puts the puzzle back.
            onStep={(step) => onView(view && !view.aside && view.ply === step.ply ? null : { ply: step.ply, aside: null })}
            onAside={(aside) => onView({ ply: null, aside })}
          />
        )}
        {finished && !playOn && why === undefined && <p className="muted walk-wait">Working out why…</p>}
        {schedule && <p className="muted">{schedule}</p>}
        {playOn && (
          <div className="play-on">
            <p>
              <strong>Playing on</strong> <span className="muted">· graded, against {playOn.opponent}</span>
            </p>
            <p role="status">{playOn.status}</p>
            <MoveList start={startOf(puzzle.fen)} plies={playOn.plies} current={playOn.current} onSelect={playOn.onSelect} />
          </div>
        )}
        {failed && <p role="alert">I couldn't get the next puzzle. {failed}</p>}
        {playOn ? (
          <div className="moment-actions main">
            {playOn.onRetry && <button className="primary" onClick={playOn.onRetry}>Try again</button>}
            {playOn.over && next}
            <button onClick={playOn.onStop} title="Back to the puzzle and its explanation">
              {playOn.over ? 'Back to the puzzle' : 'Stop playing'}
            </button>
            {!playOn.over && next}
          </div>
        ) : (
          <div className="moment-actions main">
            {finished && next}
            {puzzles.canTryAgain && (
              <button className={finished ? '' : 'primary'} onClick={puzzles.tryAgain} title="Try again (R)">
                {finished ? 'Try it again' : 'Try again'}
              </button>
            )}
            {status === 'thinking' && (
              <button onClick={onHint} disabled={!canHint} title={hint.level === 2 ? 'This counts as seeing the solution (H)' : 'Hint (H)'}>
                {['Hint', 'Show the piece', 'Show the move', 'Show the move'][hint.level]}
              </button>
            )}
            {canShow && <button onClick={puzzles.showSolution} title="Show the solution (S)">Show solution</button>}
            {canPlayOn && (
              <button onClick={onPlayOn} title="Your opponent plays on from here, in a graded game of its own">
                Play it out
              </button>
            )}
          </div>
        )}
        {finished && !playOn && <Further puzzle={puzzle} />}
      </div>
      <Remove onRemove={puzzles.remove} onRemoved={onRemoved} />
    </div>
  )
}

/** Where else to take a finished puzzle: the analysis board, the game it's from, or another program. */
function Further({ puzzle }: { puzzle: Puzzle }) {
  // Which game it's from is only looked for now: every game's moves have to be read to find it.
  const [game, setGame] = useState<{ id: string; move: number } | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    api.puzzles.game(puzzle.id, controller.signal).then(
      (found) => {
        if (!controller.signal.aborted) setGame(found)
      },
      () => {}, // it isn't kept here, so there's nothing to link to
    )
    return () => controller.abort()
  }, [puzzle.id])
  const [copied, setCopied] = useState<boolean | null>(null)
  useEffect(() => {
    if (copied === null) return
    const timer = setTimeout(() => setCopied(null), 2500)
    return () => clearTimeout(timer)
  }, [copied])
  return (
    <div className="moment-actions">
      <Button
        size="small" icon="search"
        to={analyseAddress({ fen: puzzle.fen ?? undefined, moves: [...puzzle.moves, puzzle.best], at: puzzle.moves.length, side: puzzle.color })}
      >
        Analyse this
      </Button>
      {game && <Button size="small" icon="book" to={`/analyse/games/${game.id}?move=${game.move}`}>See it in the game</Button>}
      <Button
        size="small" title="Copy the puzzle's position (FEN)"
        onClick={() => void copyText(gameFrom(puzzle.moves, puzzle.fen).fen()).then(setCopied)}
      >
        <span aria-live="polite">{copied === null ? 'Copy position' : copied ? 'Copied' : "Couldn't copy it"}</span>
      </Button>
    </div>
  )
}

/** Removing a puzzle can't be undone, so it asks first. */
function Remove({ onRemove, onRemoved }: { onRemove: () => Promise<void>; onRemoved: () => void }) {
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const remove = () => {
    setBusy(true)
    setError(null)
    onRemove().then(
      // Not if they've gone on to another puzzle meanwhile.
      () => alive.current && onRemoved(),
      (e: Error) => {
        if (!alive.current) return
        setBusy(false)
        setError(e.message)
      },
    )
  }
  if (!sure) {
    return (
      <button type="button" className="link puzzle-remove" onClick={() => setSure(true)}>
        Remove this puzzle
      </button>
    )
  }
  return (
    <div className="puzzle-removing">
      <p role={error ? 'alert' : undefined}>
        {error ? `That didn't work. ${error}` : "Remove this puzzle for good? It won't come back for review."}
      </p>
      <div className="moment-actions">
        <Button variant="danger" size="small" disabled={busy} onClick={remove}>{error ? 'Try again' : 'Remove it'}</Button>
        <Button
          size="small" disabled={busy}
          onClick={() => {
            setSure(false)
            setError(null)
          }}
        >
          Keep it
        </Button>
      </div>
    </div>
  )
}
