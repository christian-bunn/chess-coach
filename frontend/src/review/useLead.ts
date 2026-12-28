import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type MoveGrade } from '../api'
import type { ReviewSnapshot } from '../board/game'

/**
 * How many of a game's first moves were on the board when it began: a game played on from the end of an opening
 * line, or from a move of another game. Nobody graded those, so they come with no grade while the moves after them
 * have one. (A game with no grades at all hasn't been looked at yet, which is another matter.)
 */
export function leadOf(review: ReviewSnapshot): number {
  return Math.max(0, review.plies.findIndex((p) => p.grade))
}

/**
 * The review with the moves the game began with graded too, so they carry their marks like the rest: book moves as
 * book. The grades kept with the game are used (`given`); without them they're asked for here, one move at a time,
 * and handed to `onGraded` once they're all there, to be kept. They're for showing: each stays `given`, which is
 * how the sums in review.ts know to leave it out of the game's own moves. The evaluations come with them.
 */
export function useLead(review: ReviewSnapshot, onGraded?: (grades: MoveGrade[]) => void): ReviewSnapshot {
  const lead = useMemo(() => leadOf(review), [review])
  const [found, setFound] = useState<{ of: ReviewSnapshot; grades: MoveGrade[] }>({ of: review, grades: [] })
  const keep = useRef(onGraded)
  keep.current = onGraded
  useEffect(() => {
    const first = review.plies.slice(0, lead)
    if (first.every((p) => p.given)) return
    const controller = new AbortController()
    const moves = first.map((p) => p.uci)
    void (async () => {
      const grades: MoveGrade[] = []
      try {
        for (let ply = 1; ply <= lead; ply++) {
          const grade = await api.grade(moves.slice(0, ply), controller.signal, review.fen)
          if (controller.signal.aborted) return
          // The comment is written for a move of the student's; of their opponent's, the grade says what there is to say.
          grades.push({ ...grade, ply, message: grade.color === review.userColor ? grade.message : null })
          setFound({ of: review, grades: [...grades] })
        }
        keep.current?.(grades)
      } catch {
        // It's an extra: without the engine these moves stay as they came.
      }
    })()
    return () => controller.abort()
  }, [review, lead])

  return useMemo(() => {
    if (lead === 0) return review
    const asked = found.of === review ? found.grades : []
    const plies = review.plies.map((p, i) => {
      const given = i < lead && !p.grade ? (p.given ?? asked[i]) : null
      return given ? { ...p, grade: given, given } : p
    })
    const evals = review.evals.map((e, i) => e ?? (i >= 1 && i <= lead ? (plies[i - 1].given?.eval_after ?? null) : null))
    return { ...review, plies, evals }
  }, [review, lead, found])
}
