import { request, type Level, type MoveGrade } from '../../api'
import type { ReviewSnapshot, Side } from '../../board/game'
import type { Assistance, GameResult } from './useCoachGame'

// Types mirror backend/app/bots.py and backend/app/routes/bots.py.

export type AvatarShape = 'circle' | 'square' | 'triangle' | 'diamond' | 'hexagon' | 'star' | 'drop' | 'shield'

/** An opponent. (`Level` is what the rest of the app needs to know: id, name, elo, description.) */
export interface Bot extends Level {
  about: string
  rating: number
  style: string
  /** How to beat it. */
  tip: string
  greeting: string
  /** What it says when it wins, loses or draws. */
  on_win: string
  on_loss: string
  on_draw: string
  avatar: { colour: string; shape: AvatarShape }
}

export interface BotWithRecord extends Bot {
  record: { wins: number; losses: number; draws: number }
}

/** Who to play next, and why. `chance`: what the student can expect to score, 0-1. */
export interface Suggested {
  id: string
  chance: number
  reason: string
}

/** An opening a bot can be steered into, for the student to practise. */
export interface PracticeOpening {
  id: string
  name: string
  side: Side
  moves: string[]
}

export interface Opponents {
  bots: BotWithRecord[]
  rating: { rating: number; settled: boolean; best: number | null; games: number }
  suggested: Suggested
  openings: PracticeOpening[]
  /** How many brought-in games against people there are for a bot to open from, by the side the student had. */
  faced: Record<Side, number>
}

/** Where a bot's move came from, in a game that follows the student's own opponents (backend/app/faced.py). */
export interface Faced {
  /** How many of their games had this move here. 0: the games had run out, and it's the bot's own. */
  games: number
  /** How many of their games got to the position it was played in. */
  of: number
}

/** What came of recording a finished game. */
export interface RecordedGame {
  /** False if there were too few moves to count as a game. */
  recorded: boolean
  /** Whether it counted towards the student's rating, which went from `before` to `after`. */
  rated: boolean
  before: number
  after: number
  accuracy: number | null
  /** Its id among the student's games (/analyse/games/<id>), if it was kept there. */
  game: string | null
  suggested: Suggested
}

/** Something the opponent's last move threatens (backend/app/advice.py, whats_threatened). */
export interface Threat {
  uci: string
  san: string
  /** What it does, as a sentence: "24...Qxh2 would be checkmate." */
  text: string
  /** The squares that are a right answer to "what's threatened?" */
  squares: string[]
  mate: boolean
}

export interface FinishedGame {
  id: string
  bot: string
  side: Side
  mode: Assistance
  result: GameResult
  seconds: number
  /** For a game played on from a position: what it's from, and how many of the moves were there. */
  started_from: string | null
  set_plies: number
  /** For a timed game: its time control in seconds ("600+5"), and what the mover had left (seconds) after each move. */
  time_control?: string
  clocks?: (number | null)[]
  /** The threats a coached game asked about, and how many were spotted at the first try. Left out if there were none. */
  threats_asked?: number
  threats_spotted?: number
  /** The bot was asked to open as the student's own opponents did. */
  faced?: boolean
  snapshot: ReviewSnapshot
}

/** A level as the bot it is. (Every level from the server is one; one remembered from an older version may not be.) */
export const asBot = (level: Level | null): Bot | null => (level && 'avatar' in level ? (level as Bot) : null)

const opponents = () =>
  request<Omit<Opponents, 'bots'> & { bots: Omit<BotWithRecord, 'elo' | 'description'>[] }>('/bots').then(
    (found): Opponents => ({ ...found, faced: found.faced ?? { white: 0, black: 0 }, bots: found.bots.map((b) => ({ ...b, elo: b.rating, description: b.about })) }),
  )

export const playApi = {
  /** Everything for choosing who to play. */
  opponents,
  /** The bot to play now, for a page that starts a game without asking. */
  suggested: (): Promise<Bot> =>
    opponents().then(({ bots, suggested }) => bots.find((b) => b.id === suggested.id) ?? bots[0]),
  /** `opening`: a line being practised, which the bot plays its side of. `fen`: where the moves start from, if not the
   * normal starting position. `faced`: answer as the student's own opponents did, where their games go. */
  botMove: (
    moves: string[], level: string, opening: string[] | undefined, signal?: AbortSignal, fen?: string | null, faced = false,
  ) =>
    request<MoveGrade & { faced?: Faced | null }>('/bot-move', { moves, level, opening, fen, faced }, signal).then(
      // Apart from the grade, which is kept with the game.
      ({ faced: source, ...grade }): { grade: MoveGrade; faced: Faced | null } => ({
        grade: { ...grade, ply: moves.length + 1 }, faced: source ?? null,
      }),
    ),
  /** What the last of `moves` threatens, the main thing first. Empty when there's nothing real to ask about. */
  threats: (moves: string[], signal?: AbortSignal, fen?: string | null) =>
    request<Threat[]>('/threat-check', { moves, fen }, signal),
  finished: (game: FinishedGame) => request<RecordedGame>('/bots/games', game),
}
