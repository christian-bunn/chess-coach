import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Classification, type Eval, type Level, type MoveGrade } from '../../api'
import {
  UNTIMED, afterMove, cannotMate, describeTimeControl, newClock, startClock, stopClock, timeControl, timeLeft,
  TIME_CONTROLS, type Clock,
} from '../../board/clock'
import { buildGame, moveLabel, other, toMove, type Ply, type ReviewSnapshot, type Side } from '../../board/game'
import { GOOD_GRADES } from '../../board/grades'
import { play } from '../../board/sounds'
import { playApi, type PracticeOpening, type RecordedGame } from './api'
import { keepGame, keptGame } from './kept'
import { speak, stopSpeaking, whenQuiet } from './voice'

export { buildGame, moveLabel, type Ply, type ReviewSnapshot, type Side } from '../../board/game'

/**
 * setup:    choosing color and level
 * user:     waiting for the user's move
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

export interface CoachMessage {
  id: number
  kind: 'grade' | 'info' | 'over' | 'error' | 'hint'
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
  review: ReviewSnapshot | null
  reviewOpen: boolean
  assistance: Assistance
  /** The student resigned. */
  resigned: boolean
  /** The game's clocks, or null for an untimed game. */
  clock: Clock | null
  /** The time control for new games (an id from TIME_CONTROLS, or UNTIMED). */
  timeControl: string
  /** How the game ended if a side ran out of time. */
  timedOut: string | null
  /** How the game ended, once it has. */
  outcome: Outcome | null
  /** What came of recording the finished game. Null until then. */
  recorded: RecordedGame | 'sending' | 'failed' | null
  /** How many moves were already there when the student took over (a game played on from an opening). */
  setPlies: number
  /** What a game played on from a position started from: "Italian Game". Null for one from the beginning. */
  startedFrom: string | null
  /** The opening the opponent is steered into, if the student chose one to practise. */
  practising: Pick<PracticeOpening, 'name' | 'moves'> | null
}

const SETTING_KEYS = {
  retryMode: 'chess-coach.retry-mode',
  coachMode: 'chess-coach.coach-mode',
  voice: 'chess-coach.voice',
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
  review: null,
  reviewOpen: false,
  assistance: 'coached',
  resigned: false,
  clock: null,
  timeControl: UNTIMED,
  timedOut: null,
  outcome: null,
  recorded: null,
  setPlies: 0,
  startedFrom: null,
  practising: null,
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
  const obvious = plies.length < 8 || (plies.at(-1)?.san.includes('x') ?? false) || game.moves().length < 3
  const ms = obvious ? 450 + Math.random() * 450 : 700 + Math.random() * 1100
  return left === null ? ms : Math.min(ms, 150 + left * 0.02)
}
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
    assistance: loadSetting(
      SETTING_KEYS.assistance,
      ASSISTANCE,
      loadSetting(SETTING_KEYS.legacyAssisted, ['on', 'off'], 'on') === 'off' ? 'unassisted' : 'coached',
    ),
    timeControl: loadSetting(SETTING_KEYS.timeControl, [UNTIMED, ...TIME_CONTROLS.map((t) => t.id)], UNTIMED),
    ...kept?.game,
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
    const outcome = outcomeOnBoard(buildGame(s.plies), s.userColor)
    if (!outcome) return { ...s, phase: next }
    if (s.voice && s.assistance === 'coached') speak(outcome.text)
    return { ...s, phase: 'over', outcome, messages: [...s.messages, message('over', outcome.text)] }
  }

  const runBot = async () => {
    const signal = pending.current.signal
    update((s) => ({ ...s, phase: 'bot', failed: null }))
    const { plies, level, practising } = stateRef.current
    const botSide = other(stateRef.current.userColor)
    try {
      // The opponent waits for the comment on the student's move to be read, so the board stays in step with
      // the voice, and never answers instantly (thinkingTime). Its move is worked out meanwhile.
      const before = stateRef.current.clock
      const pause = thinkingTime(buildGame(plies), plies, before && before[botSide])
      const asked = Date.now()
      let thought = 0
      const reply = playApi.botMove(plies.map((p) => p.uci), level?.id ?? 'casual', practising?.moves, signal).then((g) => {
        thought = Math.max(pause, Math.min(Date.now() - asked, MAX_BOT_THINK_MS))
        return g
      })
      const [grade] = await Promise.all([reply, whenQuiet(signal), wait(pause)])
      if (signal.aborted) return
      const clock = stateRef.current.clock
      if (clock && clock[botSide] - thought <= 0) {
        timeUp(botSide)
        return
      }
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
        finishTurn(
          {
            ...s,
            clock: s.clock && afterMove(s.clock, botSide, thought),
            plies: [...s.plies, { uci: grade.uci, san: grade.san, grade }],
            evals: [...s.evals.slice(0, grade.ply), grade.eval_after],
            messages: note ? [...s.messages, note] : s.messages,
          },
          'user',
        ),
      )
      if (note) announce(note.id)
    } catch (error) {
      if (!signal.aborted) fail(error, 'bot')
    }
  }

  const continueGame = () => {
    update((s) => finishTurn({ ...s, pendingRetry: null }, 'bot'))
    if (stateRef.current.phase === 'bot') void runBot()
  }

  const gradeLastMove = async () => {
    const signal = pending.current.signal
    update((s) => ({ ...s, phase: 'grading', failed: null }))
    const { plies } = stateRef.current
    try {
      const grade = await api.grade(plies.map((p) => p.uci), signal)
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
        api.puzzles.save(plies.map((p) => p.uci)).then((r) => r.saved && onPuzzleSavedRef.current?.(), () => {})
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

  /** Start a game. Only a coached game gets comments, hints, retries and take-backs. `timing`: an id from
   * TIME_CONTROLS, or UNTIMED. `practising`: an opening for the opponent to steer into. */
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
      assistance,
      timeControl: timing,
      clock: tc ? newClock(tc) : null,
      userColor,
      level,
      id: newId(),
      practising,
      phase: userColor === 'white' ? 'user' : 'bot',
      messages: introduction(
        assistance, s.coachMode, timing, [],
        practising ? `${level.name} will go along with the ${practising.name} for as long as you do.` : undefined,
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
   * or a solved puzzle played on. A game in Play uses the time control chosen for it; one on the side has no clock.
   */
  const playOnFrom = (moves: string[], color: Side, level: Level, assistance: Assistance, intro: string) => {
    cancelPending()
    stopSpeaking()
    spent.current = 0
    const tc = main ? timeControl(stateRef.current.timeControl) : null
    const game = new Chess()
    const plies: Ply[] = moves.map((uci) => ({ uci, san: game.move(toMove(uci)).san, grade: null }))
    update((s) => ({
      ...INITIAL,
      retryMode: s.retryMode,
      coachMode: s.coachMode,
      voice: s.voice,
      timeControl: s.timeControl,
      assistance,
      id: newId(),
      setPlies: plies.length,
      clock: tc && newClock(tc),
      userColor: color,
      level,
      plies,
      evals: Array(plies.length + 1).fill(null),
      phase: game.turn() === color[0] ? 'user' : 'bot',
      messages: main ? introduction(assistance, s.coachMode, s.timeControl, moves, intro) : [message('info', intro)],
    }))
    const signal = pending.current.signal
    api
      .analyze(moves, signal)
      .then((a) => {
        if (!signal.aborted) update((s) => ({ ...s, evals: s.evals.map((e, i) => (i === moves.length ? (e ?? a.eval) : e)) }))
      })
      .catch(() => {})
    if (game.turn() !== color[0]) void runBot()
  }

  const playMove = (uci: string) => {
    const s = stateRef.current
    if (s.phase !== 'user') return
    const game = buildGame(s.plies)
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
    update((s) => ({
      ...s,
      clock: s.clock && afterMove(stopClock(s.clock), s.userColor),
      plies: [...s.plies, { uci, san, grade: null }],
      hintArrow: null,
      pieceHint: null,
    }))
    void gradeLastMove()
  }

  /** Take back the move the coach flagged. With `reveal`, also show the best move. */
  const tryAgain = (reveal: boolean) => {
    const grade = stateRef.current.pendingRetry
    if (stateRef.current.phase !== 'decision' || !grade) return
    cancelPending()
    // Numbered, so the move can be pointed at to see it on the board.
    const text = reveal ? `The best move was ${moveLabel(grade.ply - 1, grade.best_san ?? '')}. Go ahead and play it.` : retryHint(grade)
    const note = message('info', text, undefined, { speak: true, context: stateRef.current.plies.map((p) => p.uci) })
    update((s) => ({
      ...s,
      plies: s.plies.slice(0, grade.ply - 1),
      evals: s.evals.slice(0, grade.ply),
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
   * taken back. If it's the opponent's move there, they play.
   */
  const rewindTo = (ply: number) => {
    const s = stateRef.current
    if (s.phase === 'setup' || s.assistance !== 'coached' || ply < 0 || ply >= s.plies.length) return
    cancelPending()
    stopSpeaking()
    const label = ply > 0 ? moveLabel(ply - 1, s.plies[ply - 1].san) : 'the start'
    update((s) => ({
      ...s,
      plies: s.plies.slice(0, ply),
      setPlies: Math.min(s.setPlies, ply),
      evals: s.evals.slice(0, ply + 1),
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
    }))
    const after = stateRef.current
    if (buildGame(after.plies).turn() !== after.userColor[0]) void runBot()
  }

  const retryFailed = () => {
    const { failed } = stateRef.current
    update((s) => ({ ...s, messages: s.messages.filter((m) => m.kind !== 'error') }))
    if (failed === 'grade') void gradeLastMove()
    else if (failed === 'bot') void runBot()
  }

  /** Hints used at the current position. */
  const hintsHere = (s: GameState) => (s.hints.at === s.plies.length ? s.hints : { at: s.plies.length, idea: false, piece: 0 as const })
  const studentToMove = (s: GameState) => s.phase === 'user' && buildGame(s.plies).turn() === s.userColor[0]

  /** Ask for hint `level` (1: the idea, 2: the piece, 3: the move) and post it in the feed. */
  const hint = (level: 1 | 2 | 3) => {
    const s = stateRef.current
    const at = s.plies.length
    const moves = s.plies.map((p) => p.uci)
    const note = message('hint', '', undefined, { loading: true, hintLevel: level, speak: true, context: moves })
    update((s) => ({ ...s, messages: [...s.messages, note] }))
    void fill(
      note.id,
      async (signal) => {
        const result = await api.hint({ moves, student_color: s.userColor, level }, signal)
        // Only show the piece or the move on the board if the student hasn't moved on in the meantime.
        if (stateRef.current.plies.length === at) {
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
    if (s.assistance !== 'coached' || !studentToMove(s) || hintsHere(s).idea) return
    update((s) => ({ ...s, hints: { ...hintsHere(s), idea: true } }))
    hint(1)
  }

  /** ♟ Show piece, then (pressed again) ➜ Show move. */
  const revealPiece = () => {
    const s = stateRef.current
    const step = hintsHere(s).piece
    if (s.assistance !== 'coached' || !studentToMove(s) || step >= 2) return
    update((s) => ({ ...s, hints: { ...hintsHere(s), piece: (step + 1) as 1 | 2 } }))
    hint(step === 0 ? 2 : 3)
  }

  /** Give up the game. */
  const resign = () => {
    const s = stateRef.current
    if (s.phase === 'setup' || s.phase === 'over') return
    cancelPending()
    stopSpeaking()
    update((s) => ({
      ...s,
      phase: 'over',
      resigned: true,
      outcome: RESIGNED,
      clock: s.clock && stopClock(s.clock),
      pendingRetry: null,
      retryingPly: null,
      hintArrow: null,
      pieceHint: null,
      messages: [...s.messages, message('over', RESIGNED.text)],
    }))
  }

  /** `loser` ran out of time. */
  const timeUp = (loser: Side) => {
    cancelPending()
    stopSpeaking()
    play('end')
    const outcome = outcomeOnTime(buildGame(stateRef.current.plies), loser, stateRef.current.userColor)
    update((s) => ({
      ...s,
      phase: 'over',
      timedOut: outcome.text,
      outcome,
      pendingRetry: null,
      retryingPly: null,
      hintArrow: null,
      pieceHint: null,
      clock: s.clock && { ...stopClock(s.clock), [loser]: 0 },
      messages: [...s.messages, message('over', outcome.text)],
    }))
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
  })

  /** Send the finished game off to be kept, and counted towards the student's rating. */
  const record = async () => {
    const s = stateRef.current
    if (!s.outcome || !s.level || s.recorded === 'sending') return
    update((s) => ({ ...s, recorded: 'sending' }))
    const recorded = await playApi
      .finished({
        id: s.id, bot: s.level.id, side: s.userColor, mode: s.assistance, result: s.outcome.result,
        seconds: Math.round(spent.current / 1000), started_from: s.startedFrom, set_plies: s.setPlies, snapshot: snapshot(s),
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

  /** The time control for the next game. */
  const setTimeControl = (timing: string) => {
    update((s) => ({ ...s, timeControl: timing }))
    saveSetting(SETTING_KEYS.timeControl, timing)
  }

  /** Say what the game just started with playOnFrom is from. */
  const setStartedFrom = (startedFrom: string) => update((s) => ({ ...s, startedFrom }))

  const setVoice = (voice: boolean) => {
    if (!voice) stopSpeaking()
    update((s) => ({ ...s, voice }))
    saveSetting(SETTING_KEYS.voice, voice ? 'on' : 'off')
  }

  const game = useMemo(() => buildGame(state.plies), [state.plies])
  const coached = state.assistance === 'coached'
  const hints = state.hints.at === state.plies.length ? state.hints : { idea: false, piece: 0 }
  const myTurn = state.phase === 'user' && game.turn() === state.userColor[0]

  // The student's clock runs while it's their move and the game is on screen; it stops while the coach offers a
  // retry, while the review is open, and when another section is showing.
  const clockRuns = state.clock !== null && myTurn && !state.reviewOpen && !paused
  useEffect(() => {
    update((s) => {
      if (!s.clock) return s
      if (clockRuns && s.clock.running === null) return { ...s, clock: startClock(s.clock, s.userColor) }
      if (!clockRuns && s.clock.running !== null) return { ...s, clock: stopClock(s.clock) }
      return s
    })
  }, [clockRuns])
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
  const atIt = main && !paused && !state.reviewOpen && state.phase !== 'setup' && state.phase !== 'over'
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
    const keep = () => keepGame(stateRef.current, spent.current + (since.current ? Date.now() - since.current : 0))
    keep()
    window.addEventListener('pagehide', keep)
    return () => window.removeEventListener('pagehide', keep)
  }, [state])
  const resumed = useRef(!kept)
  useEffect(() => {
    if (resumed.current) return
    resumed.current = true
    nextMessageId = Math.max(nextMessageId, ...state.messages.map((m) => m.id + 1))
    if (state.phase === 'grading') void gradeLastMove()
    else if (state.phase === 'bot') void runBot()
    else if (state.phase === 'error') retryFailed()
  }, [])
  useEffect(() => {
    if (main && state.phase === 'over' && state.recorded === null) void record()
  }, [state.phase, state.recorded])

  const canReview = state.phase !== 'setup' && state.plies.some((p) => p.grade) && (coached || state.phase === 'over')
  // During an unassisted game, grades and the evaluation stay hidden (they'd be help).
  const gradesHidden = state.assistance === 'unassisted' && state.phase !== 'over'

  return {
    ...state,
    game,
    coached,
    canIdea: coached && myTurn && !hints.idea,
    /** 0: "show piece" not used yet, 1: the piece is shown (next press shows the move), 2: both shown. */
    pieceStep: hints.piece,
    canPiece: coached && myTurn && hints.piece < 2,
    gradesHidden,
    canReview,
    actions: {
      newGame, playMove, tryAgain, continueGame, retryFailed, requestIdea, revealPiece,
      openReview, closeReview, resign, rewindTo, playOnFrom, setRetryMode, setCoachMode, setVoice, setTimeControl, setStartedFrom,
      recordAgain: () => void record(),
    },
  }
}
