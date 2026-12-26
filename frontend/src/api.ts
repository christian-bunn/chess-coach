// Types mirror backend/app/grading.py and backend/app/main.py.

export type Classification =
  | 'forced'
  /** Opening theory (from Lichess's openings list) that the engine also likes. */
  | 'book'
  | 'best'
  | 'great'
  | 'excellent'
  | 'good'
  | 'inaccuracy'
  | 'mistake'
  | 'miss'
  | 'blunder'

/** Evaluation from White's point of view. */
export interface Eval {
  cp: number | null
  /** Moves until mate: positive = White mates, negative = Black mates, 0 = checkmate on the board. */
  mate: number | null
  white_win: number
}

export interface MoveGrade {
  ply: number
  color: 'white' | 'black'
  uci: string
  san: string
  classification: Classification
  win_before: number
  win_after: number
  win_loss: number
  eval_after: Eval
  best_move: string | null
  best_san: string | null
  best_line: string[]
  refutation: string[]
  material_change: number
  best_material_change: number
  missed_mate_in: number | null
  allows_mate_in: number | null
  delivers_mate: boolean
  retry_suggested: boolean
  /** The coach's comment (on the student's moves). */
  message: string | null
  /** The opening the game has reached by this move, e.g. "Italian Game" and "C50". */
  opening: string | null
  eco: string | null
}

export interface Level {
  id: string
  name: string
  elo: number
  description: string
}

export interface Analysis {
  eval: Eval
  lines: { uci: string; san: string; eval: Eval; pv: string[] }[]
}

/** Sent to the window when something of the student's may have been saved: a puzzle solved, a line learned. The day's
 * plan and the counts beside the sections listen for it. */
export const SAVED = 'coach:saved'
// Questions for the engine are POSTs too, but save nothing.
const ONLY_ASKING = /^\/(analyze|grade|hint|bot-move|speech|openings)\b/

/** Ask the backend for something. A `body` makes it a POST; what went wrong comes back as an Error to show. */
export async function request<T>(path: string, body?: unknown, signal?: AbortSignal, method?: string): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    const detail = await response.json().then((j) => j.detail, () => null)
    throw new Error(typeof detail === 'string' ? detail : `Server error (${response.status})`)
  }
  if ((method ?? (body === undefined ? 'GET' : 'POST')) !== 'GET' && !ONLY_ASKING.test(path)) window.dispatchEvent(new Event(SAVED))
  return response.json() as Promise<T>
}

export interface CoachConfig {
  /** Whether the backend can read comments aloud (a Piper voice is installed). */
  voice: boolean
}

interface PositionRequest {
  moves: string[]
  student_color: 'white' | 'black'
}

export interface HintRequest extends PositionRequest {
  /** 1: the idea, 2: the piece, 3: the move. */
  level: number
}

export interface HintResult {
  text: string
  /** The piece to move (from level 2), highlighted on the board. */
  square: string | null
  /** The move itself (level 3, UCI), shown as an arrow. */
  move: string | null
}

/** A position from one of the student's games where they went wrong (see backend/app/puzzles.py). */
export interface Puzzle {
  id: string
  /** The game up to the puzzle position (UCI); the student is to move. */
  moves: string[]
  color: 'white' | 'black'
  /** What the student played there in the game. */
  played: string
  played_san: string
  best: string
  best_san: string
  grade: Classification
  /** The coach's comment on the game move. */
  comment: string | null
  opening: string | null
  created: string
  due: string
  /** Solved at the first try this many times in a row. */
  streak: number
  reviews: number
  lapses: number
}

export interface PuzzleSummary {
  total: number
  due: number
  mastered: number
  /** When the next puzzle is due, if none is due now. */
  next_due: string | null
}

/** A saved game as listed (see backend/app/games.py). */
export interface SavedGameSummary {
  id: string
  saved: string
  moves: number
  color: 'white' | 'black'
  /** How it ended, or null if it was saved before the end. */
  result: string | null
  /** e.g. "Casual (~1400)" */
  opponent: string | null
  assistance: string | null
  opening: string | null
  accuracy: number | null
  opponent_accuracy: number | null
}

export type SaveGameRequest = Omit<SavedGameSummary, 'id' | 'saved' | 'moves'> & { snapshot: unknown }

/** A named line from Lichess's openings list. */
export interface OpeningLine {
  name: string
  eco: string
  /** From the start, UCI. */
  moves: string[]
  /** "1. e4 c5" */
  pgn: string
}

/** A book move from a position, with the named line it's part of and how many lines go through it. */
export interface BookMove {
  uci: string
  san: string
  name: string
  eco: string
  lines: number
  /** Whether the position it reaches is itself a named one. */
  named: boolean
}

export interface OpeningPosition {
  /** The opening reached so far (the last named position along the moves). */
  opening: { name: string; eco: string } | null
  /** Whether this position is itself a named one. */
  named: boolean
  moves: BookMove[]
}

export interface PracticeStep {
  /** False once the moves have left the opening's lines. */
  on_line: boolean
  /** The book moves that carry on within the opening, most lines first; none means the line is complete. */
  moves: { uci: string; san: string; lines: number }[]
}

/** An opening in the student's repertoire, with its review schedule (see backend/app/repertoire.py). */
export interface RepertoireEntry {
  id: string
  name: string
  eco: string
  moves: string[]
  side: 'white' | 'black'
  added: string
  due: string
  /** Reviews in a row without a mistake. */
  streak: number
  reviews: number
  lapses: number
  last_mistakes: number | null
}

/** How far the student has got in a course (mirrors backend/app/courses.py CourseProgress.summary). */
export interface CourseSummary {
  total: number
  learned: number
  new: number
  due: number
  mastered: number
}

export interface CourseInfo extends CourseSummary {
  id: string
  name: string
  side: 'white' | 'black'
  chapters: number
}

export interface LineProgress {
  learned: string
  due: string
  /** Reviews in a row without a mistake. */
  streak: number
  reviews: number
  lapses: number
  last_mistakes: number | null
}

export interface CourseLine {
  id: string
  /** Index into the course's chapters. */
  chapter: number
  moves: string[]
  sans: string[]
  /** Indexes of the opponent's moves that are mistakes: the line shows how to punish them. */
  traps: number[]
  /** Why each move is played, from the board and the engine's threat searches ("" where there's nothing). */
  notes: string[]
  /** A written note on the plan behind each move ("" for most moves). */
  ideas: string[]
  /** Null while the line is new. */
  progress: LineProgress | null
}

export interface Course {
  id: string
  name: string
  side: 'white' | 'black'
  chapters: string[]
  /** Each chapter's introduction ("" if it has none). */
  intros: string[]
  lines: CourseLine[]
  summary: CourseSummary
}

export interface Repertoire {
  entries: RepertoireEntry[]
  total: number
  due: number
  mastered: number
}

export const api = {
  config: () => request<CoachConfig>('/config'),
  levels: () => request<Level[]>('/levels'),
  hint: (body: HintRequest, signal?: AbortSignal) => request<HintResult>('/hint', body, signal),
  // `fen`: where the moves start from, if not the normal starting position.
  analyze: (moves: string[], signal?: AbortSignal, fen?: string) => request<Analysis>('/analyze', { moves, fen }, signal),
  grade: (moves: string[], signal?: AbortSignal, fen?: string) => request<MoveGrade>('/grade', { moves, fen }, signal),
  botMove: (moves: string[], level: string, signal?: AbortSignal, fen?: string) =>
    request<MoveGrade>('/bot-move', { moves, level, fen }, signal),
  openings: {
    featured: () => request<{ group: string; side: 'white' | 'black'; lines: OpeningLine[] }[]>('/openings/featured'),
    search: (q: string, signal?: AbortSignal) =>
      request<OpeningLine[]>(`/openings/search?q=${encodeURIComponent(q)}`, undefined, signal),
    explore: (moves: string[], signal?: AbortSignal) => request<OpeningPosition>('/openings/explore', { moves }, signal),
    practice: (target: string[], moves: string[], signal?: AbortSignal) =>
      request<PracticeStep>('/openings/practice', { target, moves }, signal),
  },
  repertoire: {
    list: () => request<Repertoire>('/repertoire'),
    add: (body: Pick<RepertoireEntry, 'name' | 'eco' | 'moves' | 'side'>) => request<RepertoireEntry>('/repertoire', body),
    /** Record a completed practice run; it only counts as a review if the opening was due. */
    review: (id: string, mistakes: number) =>
      request<{ entry: RepertoireEntry; counted: boolean }>(`/repertoire/${id}/review`, { mistakes }),
    remove: (id: string) => request<{ removed: boolean }>(`/repertoire/${id}`, undefined, undefined, 'DELETE'),
  },
  games: {
    list: () => request<SavedGameSummary[]>('/games'),
    /** A saved game in full: its summary plus the review snapshot the page saved. */
    get: <Snapshot>(id: string) => request<SavedGameSummary & { snapshot: Snapshot }>(`/games/${id}`),
    save: (body: SaveGameRequest) => request<{ id: string }>('/games', body),
    remove: (id: string) => request<{ removed: boolean }>(`/games/${id}`, undefined, undefined, 'DELETE'),
  },
  puzzles: {
    summary: () => request<PuzzleSummary>('/puzzles'),
    next: (early: boolean) => request<Puzzle | null>(`/puzzles/next${early ? '?early=true' : ''}`),
    /** Every puzzle, the soonest due first. */
    all: () => request<Puzzle[]>('/puzzles/all'),
    get: (id: string) => request<Puzzle>(`/puzzles/${id}`),
    /** Save the last move in `moves` as a puzzle, if it was a mistake (the backend checks). */
    save: (moves: string[]) => request<{ saved: boolean; id: string | null }>('/puzzles', { moves }),
    attempt: (id: string, uci: string, signal?: AbortSignal) =>
      request<{ grade: MoveGrade; correct: boolean }>(`/puzzles/${id}/attempt`, { uci }, signal),
    result: (id: string, solved: boolean) => request<Puzzle>(`/puzzles/${id}/result`, { solved }),
    remove: (id: string) => request<{ removed: boolean }>(`/puzzles/${id}`, undefined, undefined, 'DELETE'),
  },
  courses: {
    list: () => request<CourseInfo[]>('/courses'),
    get: (id: string) => request<Course>(`/courses/${id}`),
    /** Mark a line learned: it's due straight away, to play from memory. */
    learn: (id: string, line: string) =>
      request<{ line: LineProgress; summary: CourseSummary }>(`/courses/${id}/lines/${line}/learn`, {}),
    /** Record a run from memory; it only counts as a review if the line was due. */
    review: (id: string, line: string, mistakes: number) =>
      request<{ line: LineProgress; counted: boolean; summary: CourseSummary }>(`/courses/${id}/lines/${line}/review`, {
        mistakes,
      }),
    forget: (id: string, line: string) =>
      request<{ summary: CourseSummary }>(`/courses/${id}/lines/${line}`, undefined, undefined, 'DELETE'),
  },
}
