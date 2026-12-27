import { request } from '../../api'
import type { Side } from '../../board/game'

export interface LessonProgress {
  /** The step to pick it up from. */
  step: number
  /** When it was first finished, or null. */
  finished: string | null
  last: string | null
  runs: number
  /** The most steps right at the first try, in one run. */
  best: number | null
}

export interface LessonCard {
  id: string
  title: string
  why: string
  minutes: number
  part: string
  steps: number
  progress: LessonProgress
}

export interface LessonPath { lessons: LessonCard[]; next: string | null }

interface StepBase {
  fen: string
  side: Side
  /** What it says, or what it asks. */
  text: string
  /** "e2e4" */
  arrows: string[]
  marks: string[]
  hint: string
}
export type Step = StepBase & (
  | { type: 'read' }
  | { type: 'squares'; count: number }
  | { type: 'choice'; options: { text: string; move: string | null }[] }
  | { type: 'move'; moves: number }
)

export interface Lesson {
  id: string
  title: string
  why: string
  minutes: number
  takeaway: string
  part: string
  /** The tactics theme that practises the same idea. */
  theme: string | null
  steps: Step[]
  progress: LessonProgress
  after: { id: string; title: string } | null
}

export interface StepResult {
  correct: boolean
  /** The step is finished. Right but not done means there's another move to find. */
  done: boolean
  message: string
  fen: string
  /** Every move from the step's position to `fen`. */
  played: string[]
  prompt: string | null
  hint: string | null
  /** The opponent's best answer to a wrong move. */
  refutation: string | null
  found: string[]
  missed: number
  extra: string[]
}

export type DrillKind = 'square' | 'name' | 'choice' | 'route' | 'squares' | 'moves'

export interface VisionDrill {
  id: string
  title: string
  why: string
  how: string
  /** How long a run lasts. */
  seconds: number
  /** The score that moves you up a level. */
  goal: number
  /** A run of this many questions with no clock, instead of a timed one. */
  questions: number | null
  level: number
  /** Best scores by level. */
  best: Record<string, number>
  runs: number
  last: string | null
  /** The last runs, oldest first: only those since the level they were played at has been kept. */
  history: { day: string; level: number; score: number }[]
}

export interface VisionQuestion {
  drill: string
  level: number
  kind: DrillKind
  prompt: string
  answer: string[]
  fen: string | null
  side: Side
  /** Whether the board shows its letters and numbers. */
  labels: boolean
  options: string[]
  /** How many there are to find, when the student is told. */
  count: number | null
  start: string | null
  target: string | null
  avoid: string[]
  /** The fewest moves the knight needs. */
  moves: number | null
  /** Follow the moves only: the question is about the position after these moves (UCI). Empty in the other drills. */
  line: string[]
  /** The same moves as they're written: "23...Rxe2", "24.Qf8+", "Kh7". */
  notation: string[]
  /** The answer in words, for afterwards. */
  told: string
  /** What to say about each piece that isn't an answer; after a line of moves, about every other square. */
  notes: Record<string, string>
}

export interface RunResult {
  drill: string
  level: number
  right: number
  wrong: number
  score: number
  best: number
  new_best: boolean
  next_level: number
  message: string
}

const many = (name: string, values: string[]) => values.map((v) => `${name}=${encodeURIComponent(v)}`).join('&')

export const lessonsApi = {
  path: () => request<LessonPath>('/lessons'),
  lesson: (id: string) => request<Lesson>(`/lessons/${encodeURIComponent(id)}`),
  /** Squares tapped, the option's number, or the student's moves in this step so far. */
  check: (id: string, step: number, answer: string[]) => request<StepResult>(`/lessons/${id}/steps/${step}/check?${many('answer', answer)}`),
  solution: (id: string, step: number, turn: number) => request<string[]>(`/lessons/${id}/steps/${step}/solution?turn=${turn}`),
  place: (id: string, step: number) => request<LessonProgress>(`/lessons/${id}/place`, { step }),
  /** `first_try`: how many steps were right at the first try, or null when that isn't known. */
  finish: (id: string, first_try: number | null, seconds: number) => request<LessonProgress>(`/lessons/${id}/finish`, { first_try, seconds }),
}

export const visionApi = {
  drills: () => request<{ drills: VisionDrill[]; levels: number; next: string }>('/lessons/vision'),
  questions: (drill: string, level: number, n = 40) => request<VisionQuestion[]>(`/lessons/vision/${drill}/questions?level=${level}&n=${n}`),
  finish: (drill: string, body: { level: number; right: number; wrong: number; seconds: number }) =>
    request<RunResult>(`/lessons/vision/${drill}/runs`, body),
}
