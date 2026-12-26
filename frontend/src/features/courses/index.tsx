import { Chess } from 'chess.js'
import { BEST_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { useApp } from '../../state'
import { CoursePanel } from './CoursePanel'
import { useCourses } from './useCourses'

/** Opening courses, learned line by line. */
export default function CoursesPage() {
  const { playFrom } = useApp()
  const courses = useCourses()
  const b = courses.board
  return (
    <BoardStage
      title="Opening courses"
      back={{ to: '/learn', label: 'Learn' }}
      evaluation={courses.drill?.status === 'done' ? courses.drill.finalEval : undefined}
      board={{
        game: b?.game ?? new Chess(),
        orientation: b?.orientation ?? 'white',
        interactive: b?.interactive ?? false,
        userColor: b?.userColor ?? 'w',
        lastMove: b?.lastMove ?? null,
        badge: null,
        arrows: b?.arrow ? [{ startSquare: b.arrow.from, endSquare: b.arrow.to, color: BEST_ARROW }] : [],
        onMove: courses.move,
      }}
    >
      <CoursePanel courses={courses} onPlayFrom={(moves, side, name) => playFrom({ moves, side, name, back: '/learn/courses' })} />
    </BoardStage>
  )
}
