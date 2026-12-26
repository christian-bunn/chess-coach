// Mirrors backend/app/solution.py: why a solution works, a move at a time.

/** What happens after a move that isn't the solution's. */
export interface Aside {
  text: string
  /** How many of the line's moves are played before it. */
  at: number
  /** UCI: the other move, and the engine's answer to it. */
  moves: string[]
}

export interface WalkStep {
  /** Which move of the line it is, from 0. */
  ply: number
  uci: string
  /** "12.Nf7+" */
  san: string
  /** Whether it's the student's move. */
  mine: boolean
  text: string
  /** The squares the text talks about. */
  squares: string[]
  /** What's threatened, as moves to draw. */
  arrows: [string, string][]
  aside: Aside | null
}

export interface Walk {
  steps: WalkStep[]
  /** How things stand at the end, when the moves don't show it. */
  result: string | null
}
