import type { Course, CourseLine } from './api'
import { isMine } from './lines'

/** A line's moves up to `upTo`, the student's own standing out. With `onPick`, a move shows its position. */
export function Moves({ course, line, upTo, shown, onPick }: {
  course: Course
  line: CourseLine
  upTo: number
  /** How many moves are on the board, if that's not all of them. */
  shown?: number
  onPick?: (moves: number) => void
}) {
  const pairs = Array.from({ length: Math.ceil(upTo / 2) }, (_, n) => [n * 2, n * 2 + 1].filter((i) => i < upTo))
  const at = shown ?? upTo
  return (
    <ol className="courses-moves" aria-label="The moves so far">
      {pairs.map((pair) => (
        <li key={pair[0]}>
          <span className="courses-move-number">{pair[0] / 2 + 1}.</span>
          {pair.map((i) => {
            const trap = line.traps.includes(i)
            const look = `courses-move ${isMine(course, i) ? 'mine' : ''} ${trap ? 'trap' : ''} ${i === at - 1 ? 'now' : ''}`
            const san = `${line.sans[i]}${trap ? '?' : ''}`
            return onPick ? (
              <button key={i} type="button" className={look} onClick={() => onPick(i + 1)}>{san}</button>
            ) : (
              <span key={i} className={look}>{san}</span>
            )
          })}
        </li>
      ))}
    </ol>
  )
}
