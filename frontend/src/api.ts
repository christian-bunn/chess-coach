import type { Walk } from './board/walk'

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
  /** Which move of the game it is, by either side: 1 is the first, wherever the game began. */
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
  /** The coach's comment (on the student's moves), as made while the game was on: it may hold the answer back. */
  message: string | null
  /** What the coach says of the move once the game is over, with nothing held back. Null: nothing beyond the grade.
   * A grade from before there was such a thing doesn't have one. */
  looking_back?: string | null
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
  /** How many half-moves ahead the engine looked. */
  depth?: number | null
}

/** Sent to the window when something of the student's may have been saved: a puzzle solved, a line learned. The day's
 * plan and the counts beside the sections listen for it. */
export const SAVED = 'coach:saved'
/** Sent to the window when nothing answers. The app then waits for the coach to come back, and carries on. */
export const UNREACHABLE = 'coach:unreachable'
/** Sent to the window when a copy of the coach on a server wants its passcode (again): ui/Gate.tsx asks for it. */
export const LOCKED = 'coach:locked'
function unreachable(): Error {
  window.dispatchEvent(new Event(UNREACHABLE))
  return new Error("The coach isn't answering just now.")
}
// Requests that ask something and save nothing, though they're POSTs: the engine's opinion of a position or a move,
// a hint, checking an answer.
const ONLY_ASKING = /^\/(analyze|grade|hint|bot-move|speech|openings|threat)\b|\/(check|move|hint|attempt|report|questions|pgn|why-not)$/

/** Ask the backend for something. A `body` makes it a POST; what went wrong comes back as an Error to show. */
export async function request<T>(path: string, body?: unknown, signal?: AbortSignal, method?: string): Promise<T> {
  const how = method ?? (body === undefined ? 'GET' : 'POST')
  const response = await fetch(`/api${path}`, {
    method: how,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  }).catch((e: unknown) => {
    // Called off (the page moved on), which callers look for; anything else means nothing answered.
    if (signal?.aborted) throw e
    throw unreachable()
  })
  if (response.status === 401) {
    window.dispatchEvent(new Event(LOCKED))
    throw new Error('Sign in first.')
  }
  if (!response.ok) {
    const text = await response.text().catch(() => '')
    let detail: unknown = null
    try {
      detail = JSON.parse(text).detail
    } catch {
      // not JSON: the status will have to do
    }
    if (typeof detail === 'string') throw new Error(detail)
    // Nothing behind the address: a gateway says so, and while working on the code Vite's proxy answers 500 with
    // nothing in it. A 500 that says something is the coach itself going wrong, which waiting won't fix.
    if ([502, 503, 504].includes(response.status) || (response.status === 500 && !text.trim())) throw unreachable()
    throw new Error(
      response.status >= 500 ? 'Something went wrong in the coach. Try that again.' : `That didn't go through (${response.status}).`,
    )
  }
  if (how !== 'GET' && !ONLY_ASKING.test(path.split('?')[0])) window.dispatchEvent(new Event(SAVED))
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
  /** Where the moves start from, if not the normal starting position. */
  fen?: string | null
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
  /** Where the moves start from, if the game began from a position that was set up. */
  fen?: string | null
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

/** How many of the student's own games, and how they went. (A game with no result is only in `games`.) */
export interface Tally {
  games: number
  wins: number
  draws: number
  losses: number
}

/** What the student's own games as one colour did in a position (backend/app/openings.py, OwnGames.at). */
export interface OwnGames extends Tally {
  /** False when the position is further into a game than is looked up. */
  counted: boolean
  /** Each move played there, most games first. */
  moves: (Tally & { uci: string; san: string })[]
  /** The latest few of the games, and how many moves in the position was. */
  recent: { id: string; opponent: string; outcome: 'win' | 'draw' | 'loss' | null; played_at: string | null; ply: number }[]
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

/** A course, as far as the shell needs it: how many of its lines are due. (The courses pages have their own types.) */
export interface CourseInfo {
  id: string
  total: number
  learned: number
  due: number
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
  analyze: (moves: string[], signal?: AbortSignal, fen?: string | null) => request<Analysis>('/analyze', { moves, fen }, signal),
  // (The server counts a move by its number, which from a set position isn't how many there have been.)
  // `theirs`: the move was the opponent's, so the comments on it are about them.
  grade: (moves: string[], signal?: AbortSignal, fen?: string | null, theirs = false) =>
    request<MoveGrade>('/grade', { moves, fen, theirs }, signal).then((grade): MoveGrade => ({ ...grade, ply: moves.length })),
  openings: {
    featured: () => request<{ group: string; side: 'white' | 'black'; lines: OpeningLine[] }[]>('/openings/featured'),
    search: (q: string, signal?: AbortSignal) =>
      request<OpeningLine[]>(`/openings/search?q=${encodeURIComponent(q)}`, undefined, signal),
    explore: (moves: string[], signal?: AbortSignal) => request<OpeningPosition>('/openings/explore', { moves }, signal),
    practice: (target: string[], moves: string[], signal?: AbortSignal) =>
      request<PracticeStep>('/openings/practice', { target, moves }, signal),
    /** The student's own games as `color` that reached the position after `moves`. */
    mine: (moves: string[], color: 'white' | 'black', signal?: AbortSignal) =>
      request<OwnGames>('/openings/mine', { moves, color }, signal),
  },
  repertoire: {
    list: () => request<Repertoire>('/repertoire'),
    add: (body: Pick<RepertoireEntry, 'name' | 'eco' | 'moves' | 'side'>) => request<RepertoireEntry>('/repertoire', body),
    /** Record a completed practice run; it only counts as a review if the opening was due. */
    review: (id: string, mistakes: number, seconds?: number) =>
      request<{ entry: RepertoireEntry; counted: boolean }>(`/repertoire/${id}/review`, { mistakes, seconds }),
    remove: (id: string) => request<{ removed: boolean }>(`/repertoire/${id}`, undefined, undefined, 'DELETE'),
  },
  puzzles: {
    summary: () => request<PuzzleSummary>('/puzzles'),
    next: (early: boolean) => request<Puzzle | null>(`/puzzles/next${early ? '?early=true' : ''}`),
    /** Every puzzle, the soonest due first. */
    all: () => request<Puzzle[]>('/puzzles/all'),
    get: (id: string) => request<Puzzle>(`/puzzles/${id}`),
    /** Save the last move in `moves` (from the start or from `fen`) as a puzzle, if it was a mistake (the backend checks). */
    save: (moves: string[], fen?: string | null) => request<{ saved: boolean; id: string | null }>('/puzzles', { moves, fen }),
    attempt: (id: string, uci: string, signal?: AbortSignal) =>
      request<{ grade: MoveGrade; correct: boolean; close: boolean }>(`/puzzles/${id}/attempt`, { uci }, signal),
    /** `seconds`: how long it took, for the time on the Progress page. */
    result: (id: string, solved: boolean, seconds?: number) => request<Puzzle>(`/puzzles/${id}/result`, { solved, seconds }),
    /** Why the engine's move is the one, a move at a time. It takes the engine a few seconds the first time. */
    why: (id: string, signal?: AbortSignal) => request<Walk>(`/puzzles/${id}/why`, undefined, signal),
    remove: (id: string) => request<{ removed: boolean }>(`/puzzles/${id}`, undefined, undefined, 'DELETE'),
    /** The game it's from, and the move in it (1 = the first). An error if that game isn't kept here. */
    game: (id: string, signal?: AbortSignal) => request<{ id: string; move: number }>(`/puzzles/${id}/game`, undefined, signal),
  },
  courses: {
    list: () => request<CourseInfo[]>('/courses'),
  },
}
