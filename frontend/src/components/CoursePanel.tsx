import { useMemo } from 'react'
import type { CourseLine } from '../api'
import { formatEval, GOOD_GRADES, GRADE_META } from '../grades'
import { fromNow } from '../time'
import { isDue, type useCourses } from '../useCourses'
import { moveLabel } from '../useCoachGame'
import { numbered } from '../useOpenings'

type Courses = ReturnType<typeof useCourses>

interface CoursePanelProps {
  courses: Courses
  /** Start a game against the computer from the position after `moves`, playing `side`. */
  onPlayFrom: (moves: string[], side: 'white' | 'black', name: string) => void
  /** A game is in progress, so playing from here waits for a yes. */
  confirmingPlay: boolean
  onConfirmPlay: () => void
  onCancelPlay: () => void
}

const SIDE_NAMES = { white: 'White', black: 'Black' } as const
const MASTERED_STREAK = 4

/** Moves from `start` on, numbered: "5...Ne7 6.Nxe5 Ng6". */
function movesFrom(sans: string[], start: number): string {
  return sans
    .slice(start)
    .map((san, k) => {
      const i = start + k
      const n = Math.floor(i / 2) + 1
      return i % 2 === 0 ? `${n}.${san}` : k === 0 ? `${n}...${san}` : san
    })
    .join(' ')
}

/** How many moves every line of a chapter has in common. */
function sharedLength(lines: CourseLine[]): number {
  if (lines.length < 2) return Math.max(0, (lines[0]?.moves.length ?? 1) - 1)
  let n = 0
  while (lines.every((l) => l.moves[n] !== undefined && l.moves[n] === lines[0].moves[n])) n++
  return n
}

function status(line: CourseLine): string {
  if (!line.progress) return 'New'
  if (isDue(line)) return 'Due now'
  return `Next review ${fromNow(line.progress.due)}${line.progress.streak >= MASTERED_STREAK ? ' · mastered' : ''}`
}

/** Courses: learn a repertoire line by line, and review each line on its own schedule. */
export function CoursePanel(props: CoursePanelProps) {
  const { courses, confirmingPlay, onConfirmPlay, onCancelPlay } = props
  const { course, list, drill } = courses
  return (
    <section className="puzzles" aria-label="Courses">
      <div className="review-head">
        <h2>{course ? course.name : 'Courses'}</h2>
        {course && list && list.length > 1 && <button onClick={courses.close}>← All courses</button>}
      </div>
      {confirmingPlay && (
        <div className="practice wrong">
          <p>Your game in progress will be replaced. Play from here anyway?</p>
          <div className="moment-actions">
            <button className="primary" onClick={onConfirmPlay}>
              Yes, play from here
            </button>
            <button onClick={onCancelPlay}>Keep my game</button>
          </div>
        </div>
      )}
      {!course ? (
        list === null ? (
          <p className="muted">Loading…</p>
        ) : list.length === 0 ? (
          <p className="muted">No courses yet: they go in backend/data/courses/.</p>
        ) : (
          <ol className="opening-list">
            {list.map((c) => (
              <li key={c.id}>
                <button type="button" className="opening-item" onClick={() => void courses.open(c.id)}>
                  <strong>{c.name}</strong>
                  <span className="muted">
                    as {SIDE_NAMES[c.side]} · {c.learned} of {c.total} lines learned
                    {c.due > 0 && ` · ${c.due} due`}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        )
      ) : drill ? (
        <div className="review-body">
          <Run {...props} />
        </div>
      ) : (
        <Overview courses={courses} />
      )}
    </section>
  )
}

function Overview({ courses }: { courses: Courses }) {
  const { course, dueLines, newLines, startLine, start } = courses
  const chapters = useMemo(
    () =>
      course?.chapters.map((name, i) => {
        const lines = course.lines.filter((l) => l.chapter === i)
        return { name, intro: course.intros?.[i] ?? '', lines, shared: sharedLength(lines) }
      }) ?? [],
    [course],
  )
  if (!course) return null
  const { summary } = course
  const done = summary.total ? Math.round((100 * summary.learned) / summary.total) : 0
  return (
    <>
      <p className="muted puzzle-summary">
        As {SIDE_NAMES[course.side]} · {summary.learned} of {summary.total} lines learned · {summary.due} due ·{' '}
        {summary.mastered} mastered
      </p>
      <div className="course-progress" aria-label={`${done}% of the lines learned`}>
        <span style={{ width: `${done}%` }} />
      </div>
      <div className="moment-actions">
        {dueLines.length > 0 && (
          <button className="primary" onClick={() => start(dueLines[0], 'review')}>
            ▶ Review due lines ({dueLines.length})
          </button>
        )}
        {newLines.length > 0 && (
          <button className={dueLines.length > 0 ? '' : 'primary'} onClick={() => start(newLines[0], 'learn')}>
            ＋ Learn a new line ({newLines.length} to go)
          </button>
        )}
      </div>
      <div className="review-body">
        <p className="muted">
          Each line is one way the game can go, ending with your move. Learn a new line by playing it with the moves
          shown, then play it once from memory. After that it comes back on its own schedule: a day after a clean run,
          then 3 days, a week, two weeks… A run with a mistake brings it back the next day. Do the due lines first.
        </p>
        {chapters.map((ch) => {
          const learned = ch.lines.filter((l) => l.progress).length
          const due = ch.lines.filter(isDue).length
          return (
            <details key={ch.name} className="course-chapter">
              <summary>
                <strong>{ch.name}</strong>
                <span className="muted">
                  {' '}
                  · {learned}/{ch.lines.length} learned{due > 0 && <strong className="due-now"> · {due} due</strong>}
                </span>
              </summary>
              {ch.intro && <p className="course-intro">{ch.intro}</p>}
              <ol className="opening-list">
                {ch.lines.map((l) => (
                  <li key={l.id}>
                    <button
                      type="button"
                      className={`opening-item ${isDue(l) ? 'due' : ''}`}
                      onClick={() => startLine(l)}
                      title={numbered(l.sans)}
                    >
                      <strong className="course-line-moves">
                        {ch.shared > 0 ? '… ' : ''}
                        {movesFrom(l.sans, ch.shared)}
                      </strong>
                      <span className="muted">
                        {status(l)}
                        {l.traps.length > 0 && ' · has a trap'}
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </details>
          )
        })}
      </div>
    </>
  )
}

function Run({ courses, onPlayFrom }: CoursePanelProps) {
  const { course, drill, start, showAnswer, stop, nextDue, nextNew, forget } = courses
  if (!course || !drill) return null
  const { line, mode, at } = drill
  const opponent = course.side === 'white' ? 'Black' : 'White'
  const chapter = course.chapters[line.chapter]
  const next = line.sans[at]
  const yourTurn = drill.status === 'thinking' || drill.status === 'wrong'
  const done = drill.status === 'done'
  // The opponent's last move, if it's a mistake the line punishes.
  const trap = at > 0 && line.traps.includes(at - 1) ? moveLabel(at - 1, line.sans[at - 1]) : null
  const fresh = course.lines.find((l) => l.id === line.id) ?? line
  const following = done ? nextDue() : null
  const newOne = done && !following ? nextNew() : null
  const grade = drill.wrong?.grade
  const notes = line.notes ?? []
  const ideas = line.ideas ?? []
  const intro = course.intros?.[line.chapter] ?? ''
  const hasNote = (i: number) => !!(notes[i] || ideas[i])
  const mine = (i: number) => (i % 2 === 0) === (course.side === 'white')
  // Why the last two moves were played (yours and the reply), newest last.
  const recent = [at - 2, at - 1].filter((i) => i >= 0 && hasNote(i))
  // Why the move to play now is played: while learning it, or once you've asked to be shown it.
  const showWhy = yourTurn && (mode === 'learn' || drill.shown) && hasNote(at)
  // The plan in words (written for the course), then what the engine sees on the board.
  const explanation = (i: number) => (
    <>
      {ideas[i] && <span>{ideas[i]} </span>}
      {notes[i] && <span className={ideas[i] ? 'muted' : ''}>{notes[i]}</span>}
    </>
  )
  const noteItem = (i: number) => (
    <li key={i} className={mine(i) ? 'mine' : ''}>
      <strong>{moveLabel(i, line.sans[i])}</strong> {explanation(i)}
    </li>
  )

  let text: string
  if (drill.status === 'opponent') text = `${opponent} replies…`
  else if (done)
    text =
      mode === 'learn'
        ? 'Line learned. Now play it once from memory, to fix it in your head.'
        : `Line complete, with ${drill.mistakes} mistake${drill.mistakes === 1 ? '' : 's'}.`
  else if (mode === 'learn')
    text = drill.status === 'wrong' ? `Not that one: play ${moveLabel(at, next)}, shown by the arrow.` : `Play ${moveLabel(at, next)}.`
  else text = drill.status === 'wrong' ? `${drill.wrong?.san} isn't your repertoire move here. Try again.` : 'Your move.'

  return (
    <div className={`practice ${done ? 'right' : drill.status === 'wrong' ? 'wrong' : 'thinking'}`}>
      <p>
        <strong>{mode === 'learn' ? 'Learning a new line' : 'From memory'}</strong> · {chapter}
      </p>
      {/* The chapter's idea, while a new line is getting going. */}
      {mode === 'learn' && intro && at <= 8 && <p className="course-intro">{intro}</p>}
      <p>{text}</p>
      {trap && !done && (
        <p className="muted">
          {opponent}'s {trap} is a mistake: this line shows how to punish it.
        </p>
      )}
      {drill.status === 'wrong' && mode === 'review' && grade && (
        <p className="muted">
          {GOOD_GRADES.has(grade.classification)
            ? `The engine rates ${drill.wrong?.san} ${GRADE_META[grade.classification].label} too, but your repertoire plays something else here.`
            : (grade.message ?? `The engine rates ${drill.wrong?.san} ${GRADE_META[grade.classification].label}.`)}
        </p>
      )}
      {yourTurn && drill.shown && mode === 'review' && (
        <p className="muted">
          Your move here: <strong>{moveLabel(at, next)}</strong>. It's drawn on the board.
        </p>
      )}
      {done && mode === 'review' && drill.result && (
        <p className="muted">
          {drill.result.counted
            ? drill.mistakes === 0
              ? `★ A clean run: it comes back ${fromNow(drill.result.line.due)}.`
              : `It comes back ${fromNow(drill.result.line.due)}, to go over again.`
            : `Not due yet, so this run doesn't change its schedule (next review ${fromNow(drill.result.line.due)}).`}
        </p>
      )}
      {done && drill.finalEval && (
        <p className="muted">
          The engine's view where the line ends: {formatEval(drill.finalEval)} (from White's side).
        </p>
      )}
      {!done && recent.length > 0 && <ol className="course-notes">{recent.map(noteItem)}</ol>}
      {showWhy && (
        <p className="course-why">
          <strong>Why {moveLabel(at, next)}?</strong> {explanation(at)}
        </p>
      )}
      {at > 0 && !done && <p className="muted opening-played">{numbered(line.sans.slice(0, at))}</p>}
      {done && (
        <details open className="course-line-notes">
          <summary>The line, move by move</summary>
          {intro && <p className="course-intro">{intro}</p>}
          {/* From 3.c3 on: the first moves are the same in every line. */}
          <ol className="course-notes">{line.sans.map((_, i) => (i >= 4 && hasNote(i) ? noteItem(i) : null))}</ol>
        </details>
      )}
      <div className="moment-actions">
        {yourTurn && mode === 'review' && !drill.shown && <button onClick={showAnswer}>Show me</button>}
        {done ? (
          <>
            {mode === 'learn' ? (
              <button className="primary" onClick={() => start(fresh, 'review')} disabled={!fresh.progress}>
                ▶ Play it from memory
              </button>
            ) : following ? (
              <button className="primary" onClick={() => start(following, 'review')}>
                ▶ Next due line
              </button>
            ) : newOne ? (
              <button className="primary" onClick={() => start(newOne, 'learn')}>
                ＋ Learn the next new line
              </button>
            ) : null}
            {mode === 'review' && <button onClick={() => start(fresh, 'review')}>↻ Again</button>}
            <button onClick={() => onPlayFrom(line.moves, course.side, chapter)} title="Play a game against the computer from where the line ends">
              ♟ Play on from here
            </button>
            {mode === 'review' && drill.mistakes > 0 && (
              <button onClick={() => start(fresh, 'learn')} title="Play it through again with the moves shown">
                Show me the line again
              </button>
            )}
            <button onClick={stop}>← Course</button>
          </>
        ) : (
          <>
            <button onClick={stop}>Stop</button>
            {mode === 'review' && fresh.progress && (
              <button className="link" onClick={() => void forget(fresh).then(stop)} title="Put this line back to new, to learn it again">
                Relearn this line
              </button>
            )}
          </>
        )}
      </div>
    </div>
  )
}
