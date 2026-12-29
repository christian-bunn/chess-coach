import { useEffect, useMemo, useState } from 'react'
import type { OpeningLine, RepertoireEntry } from '../../api'
import { moveLabel, numbered, sans } from '../../board/game'
import { analyseAddress } from '../../board/links'
import { Link } from '../../router'
import { fromNow } from '../../time'
import { Button, Failed, Icon, Tabs } from '../../ui'
import { list as listCourses, type CourseInfo } from '../courses/api'
import { FROM_THE_START, type Named, type OpeningSide, type useOpenings } from './useOpenings'
import { YourGames } from './YourGames'

type Openings = ReturnType<typeof useOpenings>

interface OpeningsPanelProps {
  openings: Openings
  /** Back to the list of openings. */
  onClose: () => void
  /** Play a game against the computer from the position after `moves`, playing `side` (after choosing the
   * opponent). */
  onPlayFrom: (moves: string[], side: OpeningSide, name: string) => void
}

const SIDE_NAMES: Record<OpeningSide, string> = { white: 'White', black: 'Black' }
const SIDES = [{ id: 'white', label: 'White' }, { id: 'black', label: 'Black' }] as const
const MASTERED_STREAK = 4
const LONGEST = 100 // moves in a line that can be practised or kept (the backend takes no more)
const BOOK_MOVES = 6 // shown to begin with: the main ones, with the rest a tap away

const isDue = (entry: RepertoireEntry) => new Date(entry.due).getTime() <= Date.now()

/** The Openings page: pick an opening, explore its book moves, practise it from memory, keep a repertoire. */
export function OpeningsPanel(props: OpeningsPanelProps) {
  const { openings } = props
  const { line } = openings
  // While exploring, the name is the position's own: it changes as the moves do.
  const name = line && (openings.practice ? line.name : openings.here.name || line.name)
  return (
    <section className="puzzles openings" aria-label="Learn openings">
      <div className="review-head">
        <h2>{name ?? 'Learn openings'}</h2>
        {line && <button onClick={props.onClose}>All openings</button>}
      </div>
      {line ? (
        <>
          {openings.practice && line.pgn && <p className="muted puzzle-summary">{[line.eco, line.pgn].filter(Boolean).join(' · ')}</p>}
          <div className="review-body">
            {openings.practice ? <Practice {...props} /> : <Explore {...props} />}
          </div>
        </>
      ) : (
        <Choose openings={openings} />
      )}
    </section>
  )
}

function Choose({ openings }: { openings: Openings }) {
  const { featured, listFailed, loadLists, query, setQuery, results, searchFailed, searchAgain, choose, repertoire, practiseEntry } =
    openings
  const item = (l: OpeningLine) => (
    <li key={`${l.eco} ${l.pgn}`}>
      <button type="button" className="opening-item" onClick={() => choose(l)}>
        <strong>{l.name}</strong>
        <span className="muted">
          {l.eco} · {l.pgn}
        </span>
      </button>
    </li>
  )
  const entries = useMemo(
    () => (repertoire?.entries ?? []).map((e) => ({ ...e, pgn: numbered(sans(e.moves)) })),
    [repertoire],
  )
  const due = entries.filter(isDue)
  return (
    <>
      <input
        className="opening-search"
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search all 3,865 named lines, e.g. Najdorf or C50"
        aria-label="Search openings"
      />
      <div className="review-body">
        {searchFailed ? (
          <Failed error={searchFailed} onRetry={searchAgain} />
        ) : results ? (
          results.length === 0 ? (
            <p className="muted">No opening matches “{query}”.</p>
          ) : (
            <ol className="opening-list">{results.map(item)}</ol>
          )
        ) : listFailed ? (
          <Failed error={listFailed} onRetry={loadLists} />
        ) : featured === null || repertoire === null ? (
          <p className="muted">Loading…</p>
        ) : (
          <>
            <div className="moment-actions">
              <button onClick={() => choose(FROM_THE_START)}>Explore from the first move</button>
            </div>
            <h3 className="opening-group">My repertoire</h3>
            {entries.length === 0 ? (
              <p className="muted">
                Openings you add come back for practice on a schedule: due straight away, then a day after a clean
                run, then 3 days, a week, two weeks… A run with a mistake brings it back the next day.
              </p>
            ) : (
              <>
                {due.length > 0 && (
                  <div className="moment-actions">
                    <button className="primary" onClick={() => practiseEntry(due[0])}>
                      Practise the due openings ({due.length})
                    </button>
                  </div>
                )}
                <ol className="opening-list">
                  {entries.map((e) => (
                    <li key={e.id}>
                      <button
                        type="button"
                        className={`opening-item ${isDue(e) ? 'due' : ''}`}
                        onClick={() => practiseEntry(e)}
                        title="Practise this opening"
                      >
                        <strong>{e.name}</strong>
                        <span className="muted">as {SIDE_NAMES[e.side]}</span>
                        <span className="muted">{e.pgn}</span>
                        <span className="muted">
                          {isDue(e) ? <strong className="due-now">Due now</strong> : `Next review ${fromNow(e.due)}`}
                          {e.streak >= MASTERED_STREAK && ' · mastered'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ol>
              </>
            )}
            <p className="muted">
              Pick an opening to see its book moves at every step, then practise it: you play your side from memory and
              the computer plays the other side's book moves, a different variation each time.
            </p>
            {featured.map((g) => (
              <div key={g.group}>
                <h3 className="opening-group">{g.group}</h3>
                <ol className="opening-list">{g.lines.map(item)}</ol>
              </div>
            ))}
          </>
        )}
      </div>
    </>
  )
}

/** A line of moves to click through. Those after `at` are faded: they aren't on the board. */
function Path({ moves, at, onStep }: { moves: string[]; at: number; onStep: (at: number) => void }) {
  return (
    <div className="opening-path">
      {moves.map((san, i) => (
        <button
          key={i}
          type="button"
          className={`move ${i === at - 1 ? 'current' : ''} ${i >= at ? 'ahead' : ''}`}
          onClick={() => onStep(i + 1)}
          title="Show this position"
        >
          {i % 2 === 0 ? `${i / 2 + 1}. ` : ''}
          {san}
        </button>
      ))}
    </div>
  )
}

/** Adding the line on the board to the repertoire for a side, or where it stands there. */
function RepertoireButtons({ openings }: { openings: Openings }) {
  const { entryFor, addToRepertoire, removeFromRepertoire, repertoireFailed, current, here, side: natural, position } = openings
  return (
    <>
      <div className="moment-actions repertoire-row">
        {(['white', 'black'] as const).map((side) => {
          const entry = entryFor(current, side)
          return entry ? (
            <InRepertoire key={entry.id} entry={entry} onRemove={() => void removeFromRepertoire(entry.id)} />
          ) : (
            <button
              key={side}
              className={side === natural ? '' : 'link'}
              disabled={!position} // its name isn't known yet
              onClick={() => void addToRepertoire(side, current, here)}
            >
              Add to my repertoire as {SIDE_NAMES[side]}
            </button>
          )
        })}
      </div>
      {repertoireFailed && <p role="alert">That didn't work. {repertoireFailed}</p>}
    </>
  )
}

/** Removing an opening loses its reviews too, so it takes a second click. */
function InRepertoire({ entry, onRemove }: { entry: RepertoireEntry; onRemove: () => void }) {
  const [sure, setSure] = useState(false)
  if (sure) {
    return (
      <span className="in-repertoire">
        Remove it as {SIDE_NAMES[entry.side]}? Its review schedule goes too.
        <Button size="small" variant="danger" onClick={onRemove}>Remove</Button>
        <Button size="small" onClick={() => setSure(false)}>Keep it</Button>
      </span>
    )
  }
  return (
    <span className="in-repertoire">
      In your repertoire as {SIDE_NAMES[entry.side]} · next review {fromNow(entry.due)}
      <button type="button" className="link" onClick={() => setSure(true)}>
        Remove
      </button>
    </span>
  )
}

/** The courses that are about the moves on the board: one whose own position has been reached, or is where these
 * moves are heading. The one for the side being looked at comes first. */
function coursesOn(courses: CourseInfo[], moves: string[], side: OpeningSide): CourseInfo[] {
  const starts = (long: string[], short: string[]) => short.every((uci, i) => long[i] === uci)
  return courses
    .filter((c) => starts(moves, c.position) || (moves.length >= 2 && starts(c.position, moves)))
    .sort((a, b) => Number(b.side === side) - Number(a.side === side) || b.position.length - a.position.length)
    .slice(0, 3)
}

function Explore({ openings, onPlayFrom }: OpeningsPanelProps) {
  const { path, at, current, here, position, positionFailed, positionAgain, step, explore, setHover, startPractice, side, setSide, board } =
    openings
  const pathSans = useMemo(() => sans(path), [path])
  const [courses, setCourses] = useState<CourseInfo[]>([])
  useEffect(() => {
    listCourses().then(setCourses, () => {}) // without them, the explorer is as it was
  }, [])
  const taught = useMemo(() => coursesOn(courses, current, side), [courses, current, side])
  // The main book moves, and the one the line on the board goes on with. The whole list is asked for, one position
  // at a time.
  const [all, setAll] = useState<string | null>(null)
  const where = current.join(' ')
  const moves = position?.moves ?? []
  const listed = all === where ? moves : moves.filter((m, i) => i < BOOK_MOVES || m.uci === path[at])
  return (
    <>
      {pathSans.length === 0 ? (
        <span className="muted">The starting position. Any first move starts an opening.</span>
      ) : (
        <Path moves={pathSans} at={at} onStep={step} />
      )}
      {position && !position.opening && at > 0 && <p className="muted">Out of the named lines.</p>}
      {taught.length > 0 && (
        <div className="opening-courses">
          {taught.map((c) => (
            <Link key={c.id} to={`/learn/courses/${c.id}`} className="opening-course">
              <Icon name="book" size={20} />
              <span>
                <strong>Course: {c.name}</strong>
                <span className="muted">
                  As {SIDE_NAMES[c.side]} · {c.total} short lines{c.learned > 0 && ` · ${c.learned} learned`}
                </span>
              </span>
              <Icon name="right" size={18} />
            </Link>
          ))}
        </div>
      )}
      <div className="opening-side">
        <span>Your side</span>
        <Tabs options={[...SIDES]} value={side} onChange={setSide} label="Your side" />
      </div>
      <h3 className="opening-group">Book moves from here</h3>
      {position === null ? (
        positionFailed ? <Failed error={positionFailed} onRetry={positionAgain} /> : <p className="muted">Loading…</p>
      ) : position.moves.length === 0 ? (
        <p className="muted">
          The named lines end here. Step back to see the other book moves along the way, or play on with your own
          moves.
        </p>
      ) : (
        <ol className="opening-list book-moves">
          {listed.map((m) => (
            <li key={m.uci}>
              <button
                type="button"
                className="opening-item"
                onClick={() => explore(m.uci)}
                onMouseEnter={() => setHover(m.uci)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(m.uci)}
                onBlur={() => setHover(null)}
              >
                <strong>{moveLabel(at, m.san)}</strong>
                <span>{m.name}</span>
                {path[at] === m.uci && <span className="badge-line">this line</span>}
                <span className="muted">
                  {m.lines} line{m.lines === 1 ? '' : 's'}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
      {listed.length < moves.length && (
        <div className="moment-actions">
          <button onClick={() => setAll(where)}>Show all {moves.length} book moves</button>
        </div>
      )}
      <p className="muted">
        Tap a book move, or make any move on the board. The moves with the most named lines through them come first.
      </p>
      <YourGames moves={current} side={side} onPlay={explore} onHover={setHover} />
      <div className="moment-actions">
        {at > 0 && at <= LONGEST && (['white', 'black'] as const).map((as) => (
          <button key={as} className={as === side ? 'primary' : ''} onClick={() => startPractice(as)}>
            Practise as {SIDE_NAMES[as]}
          </button>
        ))}
        {!board.game.isGameOver() && (
          <button onClick={() => onPlayFrom(current, side, here.name)} title="Play a game against the computer from this position">
            Play from here as {SIDE_NAMES[side]}
          </button>
        )}
        {at > 0 && <Button to={analyseAddress({ moves: current, side })}>Analyse this</Button>}
      </div>
      {at === 0 && <p className="muted">Play or step to a first move, and you can practise the line or keep it.</p>}
      {at > 0 && at <= LONGEST && <RepertoireButtons openings={openings} />}
    </>
  )
}

function Practice({ openings, onPlayFrom }: OpeningsPanelProps) {
  const {
    practice, looking, steps, showAnswer, stopPractice, startPractice, resumePractice, recordAgain, goOverPractice, nextDue,
    practiseEntry, addToRepertoire, repertoireFailed, entryFor,
  } = openings
  const played = useMemo(() => sans(practice?.moves ?? []), [practice?.moves])
  if (!practice) return null
  const yours = played.filter((_, i) => (i % 2 === 0) === (practice.side === 'white')).length
  const answer = practice.options[0]
  const opening: Named = practice.opening
  const done = practice.status === 'done'
  const text = {
    checking: '…',
    thinking: "Your move: play the opening's move.",
    opponent: 'Your opponent is moving…',
    wrong: `${practice.wrong} isn't one of this opening's moves here. Try again.`,
    done: `Line complete. You played ${yours} move${yours === 1 ? '' : 's'} with ${practice.mistakes} mistake${practice.mistakes === 1 ? '' : 's'}.`,
    error: "I couldn't reach the backend.",
  }[practice.status]
  const review = practice.review
  const following = done ? nextDue() : null
  return (
    <div className={`practice ${done ? 'right' : practice.status}`}>
      <p>
        Practising <strong>{opening.name}</strong> as {SIDE_NAMES[practice.side]}. You play your side's moves from memory
        and the computer plays the other side's. Where the book has more than one, it picks one.
      </p>
      <p>{looking === null || done ? text : 'You’re looking back. Step forward to the last move to carry on.'}</p>
      {looking === null && practice.shown && answer && (practice.status === 'thinking' || practice.status === 'wrong') && (
        <p className="muted">
          The move: <strong>{moveLabel(practice.moves.length, answer.san)}</strong>
          {practice.options.length > 1 &&
            ` (also ${practice.options
              .slice(1, 4)
              .map((o) => o.san)
              .join(', ')})`}
          . It's drawn on the board.
        </p>
      )}
      {done && review && (
        <p className="muted">
          {review.counted
            ? practice.mistakes === 0
              ? `A clean run: it comes back ${fromNow(review.entry.due)}.`
              : `It comes back ${fromNow(review.entry.due)}, to go over again.`
            : `Not due yet, so this run doesn't change its schedule (next review ${fromNow(review.entry.due)}).`}
        </p>
      )}
      {done && practice.unsaved && <Failed error={`This run isn't saved yet. ${practice.unsaved}`} onRetry={recordAgain} />}
      {played.length > 0 && <Path moves={played} at={steps.at} onStep={steps.go} />}
      <div className="moment-actions">
        {(practice.status === 'thinking' || practice.status === 'wrong') && !practice.shown && (
          <button onClick={showAnswer}>Show me</button>
        )}
        {done || practice.status === 'error' ? (
          <>
            {!done && <button className="primary" onClick={resumePractice}>Try again</button>}
            {following ? (
              <button className="primary" onClick={() => practiseEntry(following)}>
                Next due: {following.name}
              </button>
            ) : (
              <button className={done ? 'primary' : ''} onClick={() => startPractice(practice.side, practice.target, opening)}>
                {done ? 'Practise again' : 'Start again'}
              </button>
            )}
            <button
              onClick={() => onPlayFrom(practice.moves, practice.side, opening.name)}
              title="Play a game against the computer from where the line ended"
            >
              Play on from here
            </button>
            {practice.moves.length > 0 && (
              <Button to={analyseAddress({ moves: practice.moves, side: practice.side })}>Analyse this</Button>
            )}
            <button onClick={goOverPractice} title="Step through the line you just played, with the other book moves at each point">
              Go over this line
            </button>
            {!entryFor(practice.target, practice.side) && (
              <button onClick={() => void addToRepertoire(practice.side, practice.target, opening)}>Add to my repertoire</button>
            )}
            <button onClick={stopPractice}>Back to the opening</button>
          </>
        ) : (
          <button onClick={stopPractice}>Stop</button>
        )}
      </div>
      {repertoireFailed && <p role="alert">That didn't work. {repertoireFailed}</p>}
    </div>
  )
}
