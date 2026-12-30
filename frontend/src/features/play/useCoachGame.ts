import { Chess, type Square } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Classification, type Eval, type Level, type MoveGrade } from '../../api'
import {
  UNTIMED, afterMove, cannotMate, describeTimeControl, newClock, startClock, stopClock, timeControl, timeLeft,
  type Clock,
} from '../../board/clock'
import { buildGame, gameFrom, moveLabel, other, plyOffset, sideAt, toMove, type Ply, type ReviewSnapshot, type Side } from '../../board/game'
import { GOOD_GRADES } from '../../board/grades'
import { play } from '../../board/sounds'
import { playApi, type PracticeOpening, type RecordedGame, type Threat } from './api'
import { facedIntro, type FacedMove } from './faced'
import { keepGame, keptGame, whenKeptElsewhere } from './kept'
import { speak, stopSpeaking, whenQuiet } from './voice'

export { buildGame, moveLabel, type Ply, type ReviewSnapshot, type Side } from '../../board/game'

/**
 * setup:    choosing color and level
 * user:     waiting for the user's move (the coach may be asking what the opponent's move threatens meanwhile: see
 *           ThreatCheck. The board is the student's all the same)
 * grading:  the user's move is being analysed
 * decision: the coach suggested taking the move back; waiting for "try again" / "continue"
 * bot:      the opponent is thinking
 * over:     game finished
 * error:    a request failed; the user can retry it
 */
export type Phase = 'setup' | 'user' | 'grading' | 'decision' | 'bot' | 'over' | 'error'
/** Which of the user's moves make the coach pause and offer a take-back. */
export type RetryMode = 'mistakes' | 'blunders' | 'off'
/** 'key': the coach only comments at key moments (see isKeyMove). 'all': it comments on every move. */
export type CoachMode = 'key' | 'all'
/**
 * How much help a game gets:
 * coached:    grades, comments, hints, retries and take-backs
 * graded:     every move's grade and the eval bar, but nothing else (no hints, comments, retries or take-backs)
 * unassisted: a real game: no help at all until it's over (moves are still graded quietly, for the review)
 */
export type Assistance = 'coached' | 'graded' | 'unassisted'
export const ASSISTANCE: readonly Assistance[] = ['coached', 'graded', 'unassisted']

/** From the student's side. */
export type GameResult = 'win' | 'loss' | 'draw'

/** How a game ended. */
export interface Outcome {
  result: GameResult
  /** "by checkmate", "on time". */
  how: string
  /** The whole sentence, for the review: "Checkmate. You win!" */
  text: string
}

/**
 * "What does that threaten?", asked after the opponent's move in a coached game. It's a question to think about and
 * not a lock on the board: the student can touch any piece to see where it goes, and play, as always. Touching what's
 * threatened answers it; touching anything else says nothing (looking at a piece's moves isn't a wrong answer). The
 * coach corrects a move once it has been played, never before.
 */
export interface ThreatCheck {
  /** How many moves there were when it was asked. */
  at: number
  /** What's threatened: the main thing first, then anything else that's as good an answer. */
  threats: Threat[]
  /** The threat that was found, or shown. Null while the question is still open. */
  shown: Threat | null
  /** The message that asks, which becomes the answer. */
  message: number
}

export interface CoachMessage {
  id: number
  kind: 'grade' | 'info' | 'over' | 'error' | 'hint' | 'threat'
  text: string
  /** Shown before the comment, e.g. "You found it!". */
  prefix?: string
  /** True while the text is still being fetched (hints and guidance). */
  loading?: boolean
  /** For hints: which level (1-3). */
  hintLevel?: number
  /** Read aloud (when the voice is on) once its text is final. */
  speak?: boolean
  /** The game (UCI moves) when the message was written, so the moves it mentions can be shown on the board. */
  context?: string[]
  grade?: MoveGrade
  /** A comment on the opponent's move rather than the student's. */
  opponent?: boolean
}

export interface GameState {
  /** Names the game, so that it's only recorded once. */
  id: string
  userColor: Side
  level: Level | null
  plies: Ply[]
  /** evals[n] is the evaluation after n plies; null until the engine has looked at it. */
  evals: (Eval | null)[]
  phase: Phase
  messages: CoachMessage[]
  /** The graded move the coach is offering to take back. */
  pendingRetry: MoveGrade | null
  /** Set while the user is retrying a move, so finding the right one can be celebrated. */
  retryingPly: number | null
  hintArrow: { from: string; to: string } | null
  /** Hints used at the position with `at` plies: the idea, and how far "show piece" has gone (piece, then move). */
  hints: { at: number; idea: boolean; piece: 0 | 1 | 2 }
  /** The piece the "show piece" hint is pointing at, highlighted on the board. */
  pieceHint: string | null
  failed: 'grade' | 'bot' | null
  retryMode: RetryMode
  coachMode: CoachMode
  voice: boolean
  /** Whether a coached game asks what the opponent's move threatens. */
  threatChecks: boolean
  /** The latest check. It's kept once it's answered, so the threat can stay on the board until the student moves (and
   * be there again if they take that move back). */
  threatCheck: ThreatCheck | null
  /** The positions this game has asked about and had an answer for: whether the threat was found on the board, or had
   * to be shown. (A question the student played on from without answering isn't counted either way.) */
  threatLog: { fen: string; spotted: boolean }[]
  /** What the opponent's last move left at risk, asked about or not (see askThreat). */
  standingThreat: string | null
  review: ReviewSnapshot | null
  reviewOpen: boolean
  assistance: Assistance
  /** The student resigned. */
  resigned: boolean
  /** The game's clocks, or null for an untimed game. */
  clock: Clock | null
  /** What the side that made each move had left after it (ms). Null for a move made off the clock. */
  clocks: (number | null)[]
  /** This game's own time control (an id for timeControl(), or UNTIMED). Null in a game kept by an older version. */
  timing: string | null
  /** The time control for new games (an id for timeControl(), or UNTIMED). */
  timeControl: string
  /** How the game ended if a side ran out of time. */
  timedOut: string | null
  /** How the game ended, once it has. */
  outcome: Outcome | null
  /** What came of recording the finished game. Null until then. */
  recorded: RecordedGame | 'sending' | 'failed' | null
  /** How many moves were already there when the student took over (a game played on from an opening). */
  setPlies: number
  /** The position the game began from, if it was set up (FEN). Null for the normal starting position. Everything that
   * counts moves here counts from it. */
  fen: string | null
  /** What a game played on from a position started from: "Italian Game". Null for one from the beginning. */
  startedFrom: string | null
  /** The opening the opponent is steered into, if the student chose one to practise. */
  practising: Pick<PracticeOpening, 'name' | 'moves'> | null
  /** The opponent answers as the student's own opponents did, for as long as their games go. */
  faced: boolean
  /** Where its moves came from, in such a game. */
  facedMoves: FacedMove[]
  /** Whether the next game is to be one. */
  facedNext: boolean
  /** How many moves there have to be before the student can offer a draw (again). */
  drawAgainAt: number
  /** The game is being played in another tab: this one only shows it, until the student comes back here. */
  elsewhere: boolean
}

const SETTING_KEYS = {
  retryMode: 'chess-coach.retry-mode',
  coachMode: 'chess-coach.coach-mode',
  voice: 'chess-coach.voice',
  threatChecks: 'chess-coach.threat-checks',
  assistance: 'chess-coach.assistance',
  legacyAssisted: 'chess-coach.assisted', // "on"/"off", before Graded games existed
  timeControl: 'chess-coach.time-control',
}

function loadSetting<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const saved = localStorage.getItem(key)
    if (saved !== null && (allowed as readonly string[]).includes(saved)) return saved as T
  } catch {
    // storage unavailable: fall through to the default
  }
  return fallback
}

function loadText(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function saveSetting(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // not persisted; fine
  }
}

// The student's moves that become puzzles to practise later (the backend makes sure).
const PUZZLE_GRADES: ReadonlySet<Classification> = new Set(['mistake', 'miss', 'blunder'])

// Moves of the student's that the coach always comments on (and reads aloud), even in 'key' mode.
const KEY_GRADES: ReadonlySet<Classification> = new Set(['great', 'mistake', 'miss', 'blunder'])

function isKeyMove(grade: MoveGrade, foundOnRetry: boolean): boolean {
  return foundOnRetry || KEY_GRADES.has(grade.classification) || grade.delivers_mate || grade.missed_mate_in !== null
}

/** How moves are written, the first few times. */
function notationTip(): string {
  const key = 'chess-coach.notation-tips'
  const seen = Number(loadText(key) ?? 0)
  if (seen >= 3) return ''
  saveSetting(key, String(seen + 1))
  return 'Moves are written like 11.c3: White\'s 11th move, a pawn to c3. Point at one to see it on the board.'
}

let nextMessageId = 1
function message(
  kind: CoachMessage['kind'],
  text: string,
  grade?: MoveGrade,
  extra?: Partial<Pick<CoachMessage, 'prefix' | 'loading' | 'hintLevel' | 'speak' | 'context' | 'opponent'>>,
): CoachMessage {
  return { id: nextMessageId++, kind, text, grade, ...extra }
}

/** How the game on the board ended, or null if it hasn't. */
function outcomeOnBoard(game: Chess, userColor: Side): Outcome | null {
  if (game.isCheckmate()) {
    return game.turn() === userColor[0]
      ? { result: 'loss', how: 'by checkmate', text: 'Checkmate. Your opponent wins this one.' }
      : { result: 'win', how: 'by checkmate', text: 'Checkmate. You win!' }
  }
  const draw = (how: string, text: string): Outcome => ({ result: 'draw', how, text })
  if (game.isStalemate()) return draw('by stalemate', 'Stalemate. The game is a draw.')
  if (game.isInsufficientMaterial()) {
    return draw('not enough pieces left to checkmate', 'Draw: neither side has enough material left to checkmate.')
  }
  if (game.isThreefoldRepetition()) return draw('by threefold repetition', 'Draw by threefold repetition.')
  if (game.isDrawByFiftyMoves()) return draw('by the 50-move rule', 'Draw by the 50-move rule.')
  return null
}

const AGREED: Outcome = { result: 'draw', how: 'by agreement', text: 'Draw by agreement.' }
// The opponent goes by the engine: it agrees to a draw unless it's more than a pawn better, but not in the first 30
// moves. Turned down, the student can ask again five moves later.
const DRAW_FROM = 60
const DRAW_AGAIN_AFTER = 10
const DRAW_WITHIN = 100

const RESIGNED: Outcome = { result: 'loss', how: 'by resignation', text: 'You resigned. Your opponent wins this one.' }

/** `loser` ran out of time: they lose, unless the other side couldn't checkmate anyway (a draw). */
function outcomeOnTime(game: Chess, loser: Side, userColor: Side): Outcome {
  const draw = cannotMate(game, loser === 'white' ? 'b' : 'w')
  if (loser === userColor) {
    return draw
      ? { result: 'draw', how: 'on time', text: "You ran out of time, but your opponent can't checkmate: it's a draw." }
      : { result: 'loss', how: 'on time', text: 'You ran out of time. Your opponent wins.' }
  }
  return draw
    ? { result: 'draw', how: 'on time', text: "Your opponent ran out of time, but you can't checkmate: it's a draw." }
    : { result: 'win', how: 'on time', text: 'Your opponent ran out of time. You win!' }
}

/** The game on the board. */
const gameOf = (s: Pick<GameState, 'plies' | 'fen'>): Chess => buildGame(s.plies, s.fen)

/** `clocks` once `side` has made the next move and has `clock` left. */
function noteClock(s: GameState, clock: Clock | null, side: Side): GameState['clocks'] {
  return clock ? [...s.plies.map((_, i) => s.clocks[i] ?? null), clock[side]] : s.clocks
}

/** The clocks as they stood after `ply` moves, stopped. */
function clockAt(s: GameState, ply: number): Clock | null {
  if (!s.clock) return null
  const now = stopClock(s.clock)
  const full = (timeControl(s.timing ?? s.timeControl)?.minutes ?? 5) * 60_000
  const left = (side: Side) => {
    for (let i = ply - 1; i >= s.setPlies; i--) {
      // A game kept by an older version didn't note the time: what's left now will do, if there is any.
      if (sideAt(i, s.fen) === side) return s.clocks[i] ?? (now[side] || full)
    }
    return full // it hadn't moved yet
  }
  return { ...now, white: left('white'), black: left('black') }
}

function wantsRetry(grade: MoveGrade, mode: RetryMode): boolean {
  if (!grade.retry_suggested || mode === 'off') return false
  return mode === 'mistakes' || grade.classification === 'blunder' || grade.classification === 'miss'
}

function retryHint(grade: MoveGrade): string {
  if (grade.missed_mate_in === 1) return "There's checkmate in one move here. Look at every check you can give."
  if (grade.missed_mate_in) return `There's a forced checkmate in ${grade.missed_mate_in} here. Start by looking at checks.`
  if (grade.allows_mate_in) return "Find a move that doesn't let your opponent checkmate you."
  if (grade.material_change < 0) {
    return "Find a move that doesn't give away material. Before you move, ask what your opponent can capture."
  }
  if (grade.classification === 'miss') return "There's a much stronger move here. Look for checks, captures and threats."
  return 'Take another look. What does your opponent threaten, and what can you attack?'
}

const INITIAL: GameState = {
  id: '',
  userColor: 'white',
  level: null,
  plies: [],
  evals: [null],
  phase: 'setup',
  messages: [],
  pendingRetry: null,
  retryingPly: null,
  hintArrow: null,
  hints: { at: 0, idea: false, piece: 0 },
  pieceHint: null,
  failed: null,
  retryMode: 'mistakes',
  coachMode: 'key',
  voice: false,
  threatChecks: true,
  threatCheck: null,
  threatLog: [],
  standingThreat: null,
  review: null,
  reviewOpen: false,
  assistance: 'coached',
  resigned: false,
  clock: null,
  clocks: [],
  timing: null,
  timeControl: UNTIMED,
  timedOut: null,
  outcome: null,
  recorded: null,
  setPlies: 0,
  fen: null,
  startedFrom: null,
  practising: null,
  faced: false,
  facedMoves: [],
  facedNext: false,
  drawAgainAt: 0,
  elsewhere: false,
}

const newId = () => crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`

// The most the opponent's clock is charged for one move. The backend's reply also includes the analysis for grading
// the move, which isn't the opponent thinking.
const MAX_BOT_THINK_MS = 1500
/**
 * How long the opponent takes over its move, at least. A reply that lands the instant you let go of your own piece
 * reads as a glitch rather than as an opponent, and one that always takes the same time as a machine: so it's quick in
 * the opening, when taking back, and when there's only one move, and slower in between. With a clock it doesn't spend
 * more than a sliver of what it has left. The wait runs alongside the engine's search, so it doesn't add to it.
 */
function thinkingTime(game: Chess, plies: Ply[], left: number | null): number {
  const obvious = game.moveNumber() < 5 || (plies.at(-1)?.san.includes('x') ?? false) || game.moves().length < 3
  const ms = obvious ? 450 + Math.random() * 450 : 700 + Math.random() * 1100
  return left === null ? ms : Math.min(ms, 150 + left * 0.02)
}
// How long the opponent's move is held back for the look at what it threatens, once it would have been shown. The look
// starts while the opponent is still "thinking", so it's nearly always done by then. If not, nothing is asked this time.
const MOST_THREAT_WAIT_MS = 500
// A click this soon after the question appears was meant for something else (a move made ahead of time, usually).
const NOT_AN_ANSWER_MS = 400
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * `onPuzzleSaved`: called when one of the student's moves has been saved as a puzzle.
 * `paused`: the game isn't on screen (another section is open), so the student's clock stops.
 * `main`: this is the game in Play, which survives a reload and is recorded when it ends. A game on the side (a puzzle
 * played on) isn't: it doesn't say whether it's on screen.
 */
export function useCoachGame(onPuzzleSaved?: () => void, paused?: boolean, main = paused !== undefined) {
  const [kept] = useState(() => (main ? keptGame() : null))
  const [state, setState] = useState<GameState>(() => ({
    ...INITIAL,
    retryMode: loadSetting(SETTING_KEYS.retryMode, ['mistakes', 'blunders', 'off'], 'mistakes'),
    coachMode: loadSetting(SETTING_KEYS.coachMode, ['key', 'all'], 'key'),
    voice: loadSetting(SETTING_KEYS.voice, ['on', 'off'], 'off') === 'on',
    threatChecks: loadSetting(SETTING_KEYS.threatChecks, ['on', 'off'], 'on') === 'on',
    assistance: loadSetting(
      SETTING_KEYS.assistance,
      ASSISTANCE,
      loadSetting(SETTING_KEYS.legacyAssisted, ['on', 'off'], 'on') === 'off' ? 'unassisted' : 'coached',
    ),
    timeControl: timeControl(loadText(SETTING_KEYS.timeControl) ?? '')?.id ?? UNTIMED,
    ...kept?.game,
    elsewhere: main && document.hidden, // opened behind the tab that's being played in, perhaps
  }))
  // Async handlers read and write through this ref so they never act on a stale snapshot.
  const stateRef = useRef(state)
  const update = (fn: (s: GameState) => GameState) => {
    stateRef.current = fn(stateRef.current)
    setState(stateRef.current)
  }

  // Aborting this cancels every in-flight request (on going back / a new game) so late replies are ignored.
  const pending = useRef(new AbortController())
  const cancelPending = () => {
    pending.current.abort()
    pending.current = new AbortController()
  }

  // Hints and guidance being fetched. Only a new game cancels them: after a take-back, a hint that
  // arrives late is still posted (though it isn't shown on the board any more).
  const replies = useRef(new AbortController())
  /** How long the student has been at this game (ms), not counting since `since`, when they're at it now. */
  const spent = useRef(kept?.spent ?? 0)
  const since = useRef<number | null>(null)
  /** When the threat check that's up was asked (ms). */
  const askedAt = useRef(0)
  const onPuzzleSavedRef = useRef(onPuzzleSaved)
  onPuzzleSavedRef.current = onPuzzleSaved

  /** Read message `id` aloud if it's meant to be and the voice is on. */
  const announce = (id: number) => {
    const m = stateRef.current.messages.find((m) => m.id === id)
    if (m?.speak && stateRef.current.voice) speak((m.prefix ?? '') + m.text)
  }

  const editMessage = (id: number, fn: (m: CoachMessage) => CoachMessage | null) =>
    update((s) => ({ ...s, messages: s.messages.flatMap((m) => (m.id === id ? (fn(m) ?? []) : [m])) }))

  /**
   * Fill message `id` (posted with `loading`) with the text `request` comes back with. If it fails,
   * `fallback` is shown instead; with no fallback the message is removed.
   */
  const fill = async (id: number, request: (signal: AbortSignal) => Promise<string>, fallback?: string) => {
    const signal = replies.current.signal
    let text: string | undefined
    try {
      text = await request(signal)
    } catch {
      text = fallback
    }
    if (signal.aborted) return
    editMessage(id, (m) => (text ? { ...m, text, loading: false } : null))
    announce(id)
  }

  const fail = (error: unknown, what: 'grade' | 'bot') => {
    const reason = error instanceof Error ? error.message : String(error)
    update((s) => ({
      ...s,
      phase: 'error',
      failed: what,
      messages: [...s.messages, message('error', reason)],
    }))
  }

  /** Enter `next` unless the game just ended. */
  const finishTurn = (s: GameState, next: Phase): GameState => {
    const outcome = outcomeOnBoard(gameOf(s), s.userColor)
    if (!outcome) return { ...s, phase: next }
    if (s.voice && s.assistance === 'coached') speak(outcome.text)
    return { ...s, phase: 'over', outcome, messages: [...s.messages, message('over', outcome.text)] }
  }

  /** Whether this game asks about threats. Not one on the side: the page it's on has nowhere to ask. */
  const asksThreats = (s: GameState) => main && s.assistance === 'coached' && s.threatChecks

  /**
   * The opponent has just moved, and `threats` is what that threatens: ask about it, if there's anything new to find.
   * The same threat left standing for another move isn't asked about twice, nor is a position that has come up again
   * after a take-back: the student has seen it.
   */
  const askThreat = (s: GameState, threats: Threat[]): GameState => {
    const asks = s.phase === 'user' && asksThreats(s) && threats.length > 0
    const game = gameOf(s)
    // By what's at risk, and not by the move: a loose pawn is the same threat whichever piece would take it.
    const standingThreat = asks
      ? threats[0].squares.map((q) => q + (game.get(q as Square)?.type ?? '')).concat(threats[0].mate ? 'mate' : '').join(' ')
      : null
    const quiet = { ...s, threatCheck: null, standingThreat }
    if (!asks || standingThreat === s.standingThreat) return quiet
    if (s.threatLog.some((t) => t.fen === game.fen())) return quiet
    const at = s.plies.length
    const question = message(
      'threat', `What does ${moveLabel(at - 1, s.plies[at - 1].san, s.fen)} threaten? Click it on the board if you see it, or just play your move.`,
      undefined, { speak: true, context: s.plies.map((p) => p.uci) },
    )
    askedAt.current = Date.now()
    return {
      ...quiet,
      threatCheck: { at, threats, shown: null, message: question.id },
      messages: [...s.messages, question],
    }
  }

  /** Whether the question is up and still open. */
  const asking = (s: GameState) => s.phase === 'user' && !!s.threatCheck && s.threatCheck.at === s.plies.length && !s.threatCheck.shown

  /** `s` without a question that was never answered: the student has moved on from it. */
  const dropQuestion = (s: GameState): GameState =>
    s.threatCheck && !s.threatCheck.shown
      ? { ...s, threatCheck: null, messages: s.messages.filter((m) => m.id !== s.threatCheck!.message) }
      : s

  /** `s` without its threat check, and without the question if it was never answered. */
  const dropThreat = (s: GameState): GameState => ({ ...dropQuestion(s), threatCheck: null, standingThreat: null })

  /** Count the check that's up. Only the first answer to a position counts. */
  const noteThreat = (s: GameState, spotted: boolean): GameState['threatLog'] => {
    const fen = gameOf(s).fen()
    return s.threatLog.some((t) => t.fen === fen) ? s.threatLog : [...s.threatLog, { fen, spotted }]
  }

  /** The question is answered: say what the threat is, and leave it on the board until the student moves. */
  const settleThreat = (threat: Threat, found: boolean) => {
    const check = stateRef.current.threatCheck
    if (!check) return
    stopSpeaking()
    update((s) => ({ ...s, threatLog: noteThreat(s, found), threatCheck: { ...check, shown: threat } }))
    editMessage(check.message, (m) => ({ ...m, text: `${found ? 'Yes' : 'Here it is'}: ${threat.text}` }))
    announce(check.message)
  }

  /**
   * The student has touched `square` while the question is open. On what's threatened, that's the answer. Anywhere
   * else it's only them looking at a piece and where it can go, which is theirs to do: nothing is said about it.
   */
  const answerThreat = (square: string) => {
    const s = stateRef.current
    if (!asking(s) || Date.now() - askedAt.current < NOT_AN_ANSWER_MS) return
    const threat = s.threatCheck!.threats.find((t) => t.squares.includes(square))
    if (threat) settleThreat(threat, true)
  }

  /** Ask to be shown the threat. */
  const showThreat = () => {
    const s = stateRef.current
    if (asking(s)) settleThreat(s.threatCheck!.threats[0], false)
  }

  const runBot = async () => {
    const signal = pending.current.signal
    update((s) => ({ ...s, phase: 'bot', failed: null }))
    const { plies, fen, level, practising, faced, clock: before } = stateRef.current
    const botSide = other(stateRef.current.userColor)
    const pause = thinkingTime(buildGame(plies, fen), plies, before && before[botSide])
    const asked = Date.now()
    // Its clock runs while it thinks, and stops at the most it can be charged.
    const most = Math.max(pause, MAX_BOT_THINK_MS)
    if (before) update((s) => ({ ...s, clock: startClock(before, botSide) }))
    const stop = setTimeout(() => {
      if (!signal.aborted) update((s) => (s.clock?.running === botSide ? { ...s, clock: stopClock(s.clock) } : s))
    }, most)
    try {
      // The opponent waits for the comment on the student's move to be read, so the board stays in step with
      // the voice, and never answers instantly (thinkingTime). Its move is worked out meanwhile.
      const reply = playApi.botMove(plies.map((p) => p.uci), level?.id ?? 'casual', practising?.moves, signal, fen, faced)
      // What the move threatens is looked for as soon as it's known, while the opponent still seems to be thinking. A
      // look that fails costs the question and not the move.
      const looking = asksThreats(stateRef.current)
        ? reply.then(({ grade }) => playApi.threats([...plies.map((p) => p.uci), grade.uci], signal, fen)).catch(() => [])
        : []
      const [{ grade, faced: source }] = await Promise.all([reply, whenQuiet(signal), wait(pause)])
      const threats = await Promise.race([looking, wait(MOST_THREAT_WAIT_MS).then((): Threat[] => [])])
      if (signal.aborted) return
      const thought = Math.min(Date.now() - asked, most)
      if (before && before[botSide] <= thought) {
        timeUp(botSide)
        return
      }
      const clock = before && afterMove(before, botSide, thought)
      // In a coached game, the opponent's mistakes, misses and blunders are explained too (and its inaccuracies,
      // when the coach comments on every move). The backend only writes a comment for those.
      const { assistance, coachMode } = stateRef.current
      const note =
        assistance === 'coached' && grade.message && (coachMode === 'all' || grade.classification !== 'inaccuracy')
          ? message('grade', grade.message, grade, {
              speak: true,
              opponent: true,
              context: [...plies.map((p) => p.uci), grade.uci],
            })
          : null
      update((s) =>
        askThreat(finishTurn(
          {
            ...s,
            clock,
            clocks: noteClock(s, clock, botSide),
            plies: [...s.plies, { uci: grade.uci, san: grade.san, grade }],
            evals: [...s.evals.slice(0, grade.ply), grade.eval_after],
            messages: note ? [...s.messages, note] : s.messages,
            facedMoves: source ? [...s.facedMoves, { ...source, at: grade.ply }] : s.facedMoves,
          },
          'user',
        ), threats),
      )
      if (note) announce(note.id)
      if (asking(stateRef.current)) announce(stateRef.current.threatCheck!.message)
    } catch (error) {
      if (signal.aborted) return
      update((s) => ({ ...s, clock: before })) // it's asked again, with the time it had
      fail(error, 'bot')
    } finally {
      clearTimeout(stop)
    }
  }

  const continueGame = () => {
    update((s) => finishTurn({ ...s, pendingRetry: null }, 'bot'))
    if (stateRef.current.phase === 'bot') void runBot()
  }

  const gradeLastMove = async () => {
    const signal = pending.current.signal
    update((s) => ({ ...s, phase: 'grading', failed: null }))
    const { plies, fen } = stateRef.current
    try {
      const grade = await api.grade(plies.map((p) => p.uci), signal, fen)
      if (signal.aborted) return
      const { retryingPly, retryMode, coachMode, assistance } = stateRef.current
      const coached = assistance === 'coached'
      const found = retryingPly === grade.ply && GOOD_GRADES.has(grade.classification)
      const offerRetry = coached && wantsRetry(grade, retryMode)
      const key = isKeyMove(grade, found)
      // In 'key' mode, routine moves get just their badge. Inaccuracies get a short note, read aloud like the
      // key moments (so the opponent waits for it too).
      const inaccuracy = grade.classification === 'inaccuracy'
      const show = coached && (coachMode === 'all' || key || inaccuracy)
      const note = show
        ? message('grade', grade.message ?? '', grade, {
            prefix: found ? 'You found it! ' : undefined,
            speak: key || inaccuracy,
            context: plies.map((p) => p.uci),
          })
        : null
      update((s) => ({
        ...s,
        plies: s.plies.map((p, i) => (i === grade.ply - 1 ? { ...p, grade } : p)),
        evals: [...s.evals.slice(0, grade.ply), grade.eval_after],
        messages: note ? [...s.messages, note] : s.messages,
        retryingPly: null,
        phase: offerRetry ? 'decision' : s.phase,
        pendingRetry: offerRetry ? grade : null,
      }))
      if (note) announce(note.id)
      // Mistakes come back later as puzzles. Not while retrying: the position is saved already.
      if ((PUZZLE_GRADES.has(grade.classification) || grade.missed_mate_in !== null) && retryingPly === null) {
        api.puzzles.save(plies.map((p) => p.uci), fen).then((r) => r.saved && onPuzzleSavedRef.current?.(), () => {})
      }
      if (!offerRetry) continueGame()
    } catch (error) {
      if (!signal.aborted) fail(error, 'grade')
    }
  }

  /** What a game starts with: where it's from, how much help there is, and the time. */
  const introduction = (assistance: Assistance, coachMode: CoachMode, timing: string, moves: string[], from?: string): CoachMessage[] => {
    const tc = timeControl(timing)
    const help =
      assistance === 'unassisted'
        ? "No help until it's over. Your moves are graded quietly, for the review afterwards."
        : assistance === 'graded'
          ? "Every move shows its grade, but there are no hints, comments or take-backs. The review comes afterwards."
          : (coachMode === 'key'
              ? "Every move gets a grade, and I'll speak up when it matters. If you slip up, you can try again."
              : "I'll comment on every move, and if you slip up, you can try again.")
    const tip = assistance === 'coached' && notationTip()
    return [message('info', [from, help, tc && describeTimeControl(tc), tip].filter(Boolean).join('\n'), undefined, { context: moves })]
  }

  /** Start a game. Only a coached game gets comments, hints, retries and take-backs. `timing`: an id for
   * timeControl(), or UNTIMED. `practising`: an opening for the opponent to steer into. (Whether it answers as the
   * student's own opponents did is setFaced's, for this and for playOnFrom.) */
  const newGame = (
    color: Side | 'random',
    level: Level,
    assistance: Assistance = 'coached',
    timing: string = stateRef.current.timeControl,
    practising: GameState['practising'] = null,
  ) => {
    cancelPending()
    stopSpeaking()
    play('start')
    replies.current.abort()
    replies.current = new AbortController()
    spent.current = 0
    const userColor: Side = color === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : color
    saveSetting(SETTING_KEYS.assistance, assistance)
    saveSetting(SETTING_KEYS.timeControl, timing)
    const tc = timeControl(timing)
    update((s) => ({
      ...INITIAL,
      retryMode: s.retryMode,
      coachMode: s.coachMode,
      voice: s.voice,
      threatChecks: s.threatChecks,
      assistance,
      timeControl: timing,
      clock: tc ? newClock(tc) : null,
      timing,
      userColor,
      level,
      id: newId(),
      practising,
      faced: s.facedNext,
      facedNext: s.facedNext,
      phase: userColor === 'white' ? 'user' : 'bot',
      messages: introduction(
        assistance, s.coachMode, timing, [],
        s.facedNext ? facedIntro(level.name, practising?.name)
          : practising ? `${level.name} will go along with the ${practising.name} for as long as you do.` : undefined,
      ),
    }))
    const signal = pending.current.signal
    api
      .analyze([], signal)
      .then((a) => {
        if (!signal.aborted) update((s) => ({ ...s, evals: [s.evals[0] ?? a.eval, ...s.evals.slice(1)] }))
      })
      .catch(() => {}) // the eval bar just stays centred
    if (userColor === 'black') void runBot()
  }

  /**
   * Start a game from a position reached by `moves` (from the start), with the student playing `color`: an opening,
   * or a solved puzzle played on. With `fen` the moves start from there, and there may be none: a position that was set
   * up. A game in Play uses the time control chosen for it; one on the side has no clock.
   */
  const playOnFrom = (
    moves: string[], color: Side, level: Level, assistance: Assistance, intro: string, fen: string | null = null,
  ) => {
    cancelPending()
    stopSpeaking()
    replies.current.abort() // a hint for the last game isn't one for this
    replies.current = new AbortController()
    spent.current = 0
    const tc = main ? timeControl(stateRef.current.timeControl) : null
    const game = gameFrom([], fen)
    const plies: Ply[] = moves.map((uci) => ({ uci, san: game.move(toMove(uci)).san, grade: null }))
    update((s) => ({
      ...INITIAL,
      retryMode: s.retryMode,
      coachMode: s.coachMode,
      voice: s.voice,
      threatChecks: s.threatChecks,
      timeControl: s.timeControl,
      assistance,
      id: newId(),
      setPlies: plies.length,
      fen,
      faced: s.facedNext,
      facedNext: s.facedNext,
      clock: tc && newClock(tc),
      timing: tc?.id ?? UNTIMED,
      userColor: color,
      level,
      plies,
      evals: Array(plies.length + 1).fill(null),
      phase: game.turn() === color[0] ? 'user' : 'bot',
      messages: main ? introduction(assistance, s.coachMode, s.timeControl, moves, s.facedNext ? `${intro} ${facedIntro(level.name)}` : intro) : [message('info', intro)],
    }))
    const signal = pending.current.signal
    api
      .analyze(moves, signal, fen)
      .then((a) => {
        if (!signal.aborted) update((s) => ({ ...s, evals: s.evals.map((e, i) => (i === moves.length ? (e ?? a.eval) : e)) }))
      })
      .catch(() => {})
    if (game.turn() !== color[0]) void runBot()
  }

  const playMove = (uci: string) => {
    const s = stateRef.current
    if (s.phase !== 'user') return
    const game = gameOf(s)
    if (game.turn() !== s.userColor[0]) return
    let san: string
    try {
      san = game.move(toMove(uci)).san
    } catch {
      return // illegal
    }
    if (s.clock && timeLeft(s.clock, s.userColor) <= 0) {
      timeUp(s.userColor)
      return
    }
    stopSpeaking() // the student has moved on
    update((now) => {
      // A question about the threat that was left open goes: the move is the answer, and it's the move that's graded.
      const s = dropQuestion(now)
      const clock = s.clock && afterMove(stopClock(s.clock), s.userColor)
      return {
        ...s,
        clock,
        clocks: noteClock(s, clock, s.userColor),
        plies: [...s.plies, { uci, san, grade: null }],
        hintArrow: null,
        pieceHint: null,
      }
    })
    void gradeLastMove()
  }

  /** Take back the move the coach flagged. With `reveal`, also show the best move. */
  const tryAgain = (reveal: boolean) => {
    const grade = stateRef.current.pendingRetry
    if (stateRef.current.phase !== 'decision' || !grade) return
    cancelPending()
    // Numbered, so the move can be pointed at to see it on the board.
    const text = reveal ? `The best move was ${moveLabel(grade.ply - 1, grade.best_san ?? '', stateRef.current.fen)}. Go ahead and play it.` : retryHint(grade)
    const note = message('info', text, undefined, { speak: true, context: stateRef.current.plies.map((p) => p.uci) })
    update((s) => ({
      ...s,
      plies: s.plies.slice(0, grade.ply - 1),
      evals: s.evals.slice(0, grade.ply),
      // The time it took is gone, but the seconds for having moved go back with the move.
      clock: s.clock && { ...s.clock, [s.userColor]: Math.max(0, s.clock[s.userColor] - s.clock.increment) },
      clocks: s.clocks.slice(0, grade.ply - 1),
      phase: 'user',
      pendingRetry: null,
      retryingPly: reveal ? null : grade.ply,
      hintArrow:
        reveal && grade.best_move ? { from: grade.best_move.slice(0, 2), to: grade.best_move.slice(2, 4) } : null,
      messages: [...s.messages, note],
    }))
    announce(note.id)
  }

  /**
   * Go back to the position after `ply` moves and play on from there (coached games only): everything after it is
   * taken back, and the clocks go back with it. If it's the opponent's move there, they play. A game that had ended
   * becomes another game, kept separately when it ends in its turn. A position that was set up is as far back as it goes.
   */
  const rewindTo = (ply: number) => {
    const s = stateRef.current
    if (s.phase === 'setup' || s.assistance !== 'coached' || ply < (s.fen ? s.setPlies : 0) || ply >= s.plies.length) return
    cancelPending()
    stopSpeaking()
    const label = ply > 0 ? moveLabel(ply - 1, s.plies[ply - 1].san, s.fen) : s.fen ? 'the set position' : 'the start'
    if (s.outcome) spent.current = 0 // that time was counted with the game that ended
    update((now) => {
      const s = dropThreat(now)
      return {
        ...s,
        ...(s.outcome && { id: newId(), recorded: null, threatLog: [] }), // those were counted with it too
        clock: clockAt(s, ply),
        clocks: s.clocks.slice(0, ply),
        hints: INITIAL.hints,
        drawAgainAt: 0,
        plies: s.plies.slice(0, ply),
        setPlies: Math.min(s.setPlies, ply),
        evals: s.evals.slice(0, ply + 1),
        facedMoves: s.facedMoves.filter((m) => m.at <= ply),
        phase: 'user',
        resigned: false,
        timedOut: null,
        outcome: null,
        pendingRetry: null,
        retryingPly: null,
        hintArrow: null,
        pieceHint: null,
        failed: null,
        messages: [
          ...s.messages,
          message('info', `Went back to ${label} to play on from there.`, undefined, { context: s.plies.map((p) => p.uci) }),
        ],
      }
    })
    const after = stateRef.current
    if (gameOf(after).turn() !== after.userColor[0]) void runBot()
  }

  const retryFailed = () => {
    const { failed } = stateRef.current
    update((s) => ({ ...s, messages: s.messages.filter((m) => m.kind !== 'error') }))
    if (failed === 'grade') void gradeLastMove()
    else if (failed === 'bot') void runBot()
  }

  /** Hints used at the current position. */
  const hintsHere = (s: GameState) => (s.hints.at === s.plies.length ? s.hints : { at: s.plies.length, idea: false, piece: 0 as const })
  const studentToMove = (s: GameState) => s.phase === 'user' && gameOf(s).turn() === s.userColor[0]

  /** Ask for hint `level` (1: the idea, 2: the piece, 3: the move) and post it in the feed. */
  const hint = (level: 1 | 2 | 3) => {
    const s = stateRef.current
    const moves = s.plies.map((p) => p.uci)
    const note = message('hint', '', undefined, { loading: true, hintLevel: level, speak: true, context: moves })
    update((s) => ({ ...s, messages: [...s.messages, note] }))
    void fill(
      note.id,
      async (signal) => {
        const result = await api.hint({ moves, student_color: s.userColor, level, fen: s.fen }, signal)
        // Only show the piece or the move on the board if the student hasn't moved on in the meantime.
        const now = stateRef.current.plies
        if (now.length === moves.length && now.every((p, i) => p.uci === moves[i])) {
          const { move, square } = result
          if (move) update((s) => ({ ...s, hintArrow: { from: move.slice(0, 2), to: move.slice(2, 4) } }))
          else if (square) update((s) => ({ ...s, pieceHint: square }))
        }
        return result.text
      },
      "I couldn't come up with a hint just now.",
    )
  }

  /** 💡 Hint: point toward the idea. */
  const requestIdea = () => {
    const s = stateRef.current
    if (asking(s)) return showThreat() // the threat is the first thing a hint would point to
    if (s.assistance !== 'coached' || !studentToMove(s) || hintsHere(s).idea) return
    update((s) => ({ ...s, hints: { ...hintsHere(s), idea: true } }))
    hint(1)
  }

  /** ♟ Show piece, then (pressed again) ➜ Show move. */
  const revealPiece = () => {
    const s = stateRef.current
    if (asking(s)) return showThreat()
    const step = hintsHere(s).piece
    if (s.assistance !== 'coached' || !studentToMove(s) || step >= 2) return
    update((s) => ({ ...s, hints: { ...hintsHere(s), piece: (step + 1) as 1 | 2 } }))
    hint(step === 0 ? 2 : 3)
  }

  /** End the game some other way than on the board. */
  const endGame = (outcome: Outcome, how: Partial<GameState> = {}) => {
    cancelPending()
    stopSpeaking()
    update((now) => {
      const s = dropThreat(now)
      return {
        ...s,
        phase: 'over',
        outcome,
        clock: s.clock && stopClock(s.clock),
        pendingRetry: null,
        retryingPly: null,
        hintArrow: null,
        pieceHint: null,
        messages: [...s.messages, message('over', outcome.text)],
        ...how,
      }
    })
  }

  /** Give up the game. */
  const resign = () => {
    const { phase } = stateRef.current
    if (phase !== 'setup' && phase !== 'over') endGame(RESIGNED, { resigned: true })
  }

  /** Offer a draw, on the student's move. The opponent's answer comes from the engine's evaluation (DRAW_FROM). */
  const offerDraw = () => {
    const s = stateRef.current
    const played = s.plies.length
    if (!studentToMove(s) || played < s.drawAgainAt) return
    const name = s.level?.name ?? 'Your opponent'
    const turnDown = (text: string, drawAgainAt: number) =>
      update((s) => ({ ...s, drawAgainAt, messages: [...s.messages, message('info', text)] }))
    // By the moves' own numbers: a position from move 40 is past that already.
    const first = DRAW_FROM - plyOffset(s.fen)
    if (played < first) {
      turnDown(`${name} won't agree to a draw in the first 30 moves.`, first)
      return
    }
    const now = s.evals[played]
    const forBot = s.userColor === 'white' ? -1 : 1 // evaluations are from White's side
    const agrees = !!now && (now.mate !== null ? now.mate * forBot < 0 : now.cp !== null && now.cp * forBot <= DRAW_WITHIN)
    if (agrees) {
      play('end')
      endGame(AGREED)
    } else {
      turnDown(`${name} turns down the draw and plays on. You can ask again in ${DRAW_AGAIN_AFTER / 2} moves.`, played + DRAW_AGAIN_AFTER)
    }
  }

  /** `loser` ran out of time. */
  const timeUp = (loser: Side) => {
    play('end')
    const { userColor, clock } = stateRef.current
    const outcome = outcomeOnTime(gameOf(stateRef.current), loser, userColor)
    endGame(outcome, { timedOut: outcome.text, clock: clock && { ...stopClock(clock), [loser]: 0 } })
  }

  /** Open the game review, on the game as it stands now. (Outside coached games, only once it's over.) */
  const openReview = () => {
    const s = stateRef.current
    if (s.phase === 'setup' || !s.plies.some((p) => p.grade) || (s.assistance !== 'coached' && s.phase !== 'over')) return
    stopSpeaking()
    update((s) => ({ ...s, review: snapshot(s), reviewOpen: true }))
  }

  const snapshot = (s: GameState): ReviewSnapshot => ({
    plies: s.plies, evals: s.evals, userColor: s.userColor, result: s.phase === 'over' ? (s.outcome?.text ?? null) : null,
    fen: s.fen,
  })

  /** Send the finished game off to be kept, and counted towards the student's rating. */
  const record = async () => {
    const s = stateRef.current
    if (!s.outcome || !s.level || s.recorded === 'sending') return
    update((s) => ({ ...s, recorded: 'sending' }))
    const tc = s.clock && timeControl(s.timing ?? '')
    const timed = tc && {
      time_control: `${tc.minutes * 60}${tc.increment ? `+${tc.increment}` : ''}`,
      clocks: s.plies.map((_, i) => (s.clocks[i] == null ? null : Math.round(s.clocks[i] / 100) / 10)),
    }
    const recorded = await playApi
      .finished({
        id: s.id, bot: s.level.id, side: s.userColor, mode: s.assistance, result: s.outcome.result,
        seconds: Math.round(spent.current / 1000), started_from: s.startedFrom, set_plies: s.setPlies, snapshot: snapshot(s),
        ...timed,
        ...(s.faced && { faced: true }),
        ...(s.threatLog.length > 0 && {
          threats_asked: s.threatLog.length, threats_spotted: s.threatLog.filter((t) => t.spotted).length,
        }),
      })
      .catch(() => 'failed' as const)
    if (stateRef.current.id === s.id) update((now) => ({ ...now, recorded }))
  }

  const closeReview = () => update((s) => ({ ...s, reviewOpen: false }))

  const setRetryMode = (retryMode: RetryMode) => {
    update((s) => ({ ...s, retryMode }))
    saveSetting(SETTING_KEYS.retryMode, retryMode)
  }

  const setCoachMode = (coachMode: CoachMode) => {
    update((s) => ({ ...s, coachMode }))
    saveSetting(SETTING_KEYS.coachMode, coachMode)
  }

  /** Turned off, it also lets go of a question that's open. */
  const setThreatChecks = (threatChecks: boolean) => {
    update((s) => {
      const now = { ...s, threatChecks }
      return !threatChecks && asking(s) ? dropThreat(now) : now
    })
    saveSetting(SETTING_KEYS.threatChecks, threatChecks ? 'on' : 'off')
  }

  /** The time control for the next game. */
  const setTimeControl = (timing: string) => {
    update((s) => ({ ...s, timeControl: timing }))
    saveSetting(SETTING_KEYS.timeControl, timing)
  }

  /** Whether the next game's opponent answers as the student's own opponents did. */
  const setFaced = (facedNext: boolean) => update((s) => ({ ...s, facedNext }))

  /** Say what the game just started with playOnFrom is from. */
  const setStartedFrom = (startedFrom: string) => update((s) => ({ ...s, startedFrom }))

  const setVoice = (voice: boolean) => {
    if (!voice) stopSpeaking()
    update((s) => ({ ...s, voice }))
    saveSetting(SETTING_KEYS.voice, voice ? 'on' : 'off')
  }

  const game = useMemo(() => buildGame(state.plies, state.fen), [state.plies, state.fen])
  const coached = state.assistance === 'coached'
  const hints = state.hints.at === state.plies.length ? state.hints : { idea: false, piece: 0 }
  const myTurn = state.phase === 'user' && game.turn() === state.userColor[0]
  const checking = asking(state)

  // The student's clock runs while it's their move and the game is on screen; it stops while the coach offers a
  // retry, while the review is open, and when another section is showing. A question about a threat doesn't stop
  // it: the board is theirs to move on. (The opponent's is started and stopped by runBot.)
  const clockRuns = state.clock !== null && myTurn && !state.reviewOpen && !paused && !state.elsewhere
  const running = state.clock?.running ?? null
  useEffect(() => {
    update((s) => {
      if (!s.clock) return s
      if (clockRuns && s.clock.running === null) return { ...s, clock: startClock(s.clock, s.userColor) }
      if (!clockRuns && s.clock.running === s.userColor) return { ...s, clock: stopClock(s.clock) }
      return s
    })
  }, [clockRuns, running])
  // Running out of time ends the game.
  useEffect(() => {
    const c = state.clock
    if (!c?.running) return
    const timer = setTimeout(() => {
      const now = stateRef.current.clock
      if (now?.running && timeLeft(now, now.running) <= 0) timeUp(now.running)
    }, timeLeft(c, c.running) + 30)
    return () => clearTimeout(timer)
  }, [state.clock])

  // The game in Play: how long the student has been at it, keeping it through a reload, and recording it at the end.
  const atIt = main && !paused && !state.elsewhere && !state.reviewOpen && state.phase !== 'setup' && state.phase !== 'over'
  useEffect(() => {
    if (!atIt) return
    since.current = Date.now()
    return () => {
      spent.current += Date.now() - (since.current ?? Date.now())
      since.current = null
    }
  }, [atIt])
  useEffect(() => {
    if (!main) return
    const keep = () => {
      if (stateRef.current.elsewhere) return // the other tab's to keep
      keepGame(stateRef.current, spent.current + (since.current ? Date.now() - since.current : 0))
    }
    keep()
    // Leaving the window may be going to another tab, which charges the clock up to now.
    window.addEventListener('pagehide', keep)
    window.addEventListener('blur', keep)
    return () => {
      window.removeEventListener('pagehide', keep)
      window.removeEventListener('blur', keep)
    }
  }, [state])
  /** Take up a kept game where it was left. */
  const carryOn = () => {
    const { phase, messages } = stateRef.current
    nextMessageId = Math.max(nextMessageId, ...messages.map((m) => m.id + 1))
    if (phase === 'grading') void gradeLastMove()
    else if (phase === 'bot') void runBot()
    else if (phase === 'error') retryFailed()
  }
  const resumed = useRef(!kept)
  useEffect(() => {
    if (resumed.current) return
    resumed.current = true
    if (!stateRef.current.elsewhere) carryOn()
  }, [])
  // With the app open in two tabs, the game is played in the one being used. The other follows it and does nothing
  // of its own (it would keep its old game over this one), until the student comes back to it.
  useEffect(() => {
    if (!main) return
    const adopt = (elsewhere: boolean) => {
      const found = keptGame()
      if (found) spent.current = found.spent
      update((s) => ({ ...s, hintArrow: null, pieceHint: null, ...found?.game, elsewhere }))
    }
    const stopFollowing = whenKeptElsewhere(() => {
      cancelPending()
      replies.current.abort()
      replies.current = new AbortController()
      stopSpeaking()
      adopt(true)
    })
    const back = () => {
      if (!stateRef.current.elsewhere || document.hidden) return
      adopt(false)
      carryOn()
    }
    const signs = ['focus', 'pointerdown', 'keydown'] as const
    signs.forEach((sign) => window.addEventListener(sign, back))
    document.addEventListener('visibilitychange', back)
    return () => {
      stopFollowing()
      signs.forEach((sign) => window.removeEventListener(sign, back))
      document.removeEventListener('visibilitychange', back)
    }
  }, [])
  useEffect(() => {
    if (main && !state.elsewhere && state.phase === 'over' && state.recorded === null) void record()
  }, [state.phase, state.recorded, state.elsewhere])

  const canReview = state.phase !== 'setup' && state.plies.some((p) => p.grade) && (coached || state.phase === 'over')
  // Taking back goes to the student's last turn, whoever's move it is now. A set position's own moves stay.
  const played = state.plies.length
  const lastTurn = played - 1 - (sideAt(played - 1, state.fen) === state.userColor ? 0 : 1)
  const canTakeBack = coached && state.phase !== 'setup' && state.phase !== 'over' && lastTurn >= state.setPlies
  // During an unassisted game, grades and the evaluation stay hidden (they'd be help).
  const gradesHidden = state.assistance === 'unassisted' && state.phase !== 'over'

  return {
    ...state,
    game,
    coached,
    /** The coach is asking what the opponent's move threatens, and hasn't had an answer. */
    asking: checking,
    /** (While that question is open, a hint answers it.) */
    canIdea: checking || (coached && myTurn && !hints.idea),
    /** 0: "show piece" not used yet, 1: the piece is shown (next press shows the move), 2: both shown. */
    pieceStep: hints.piece,
    canPiece: checking || (coached && myTurn && hints.piece < 2),
    /** How the game's threat checks have gone. */
    threatTally: { asked: state.threatLog.length, spotted: state.threatLog.filter((t) => t.spotted).length },
    gradesHidden,
    canReview,
    canTakeBack,
    canOfferDraw: myTurn && played >= state.drawAgainAt,
    actions: {
      newGame, playMove, tryAgain, continueGame, retryFailed, requestIdea, revealPiece,
      openReview, closeReview, resign, offerDraw, rewindTo, playOnFrom, setRetryMode, setCoachMode, setVoice, setTimeControl, setFaced, setStartedFrom,
      answerThreat, showThreat, setThreatChecks,
      recordAgain: () => void record(),
      takeBack: () => canTakeBack && rewindTo(lastTurn),
    },
  }
}
