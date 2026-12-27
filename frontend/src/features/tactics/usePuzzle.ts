import { useEffect, useMemo, useRef, useState } from 'react'
import type { Chess } from 'chess.js'
import type { BoardProps, Mark } from '../../board/Board'
import { BEST_ARROW, MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import { gameFrom, squaresOf, toMove } from '../../board/game'
import type { Aside, Walk } from '../../board/walk'
import { tactics, type Answer, type TacticsPuzzle, type Verdict as Judged } from './api'
import { compareLine, reached, tapSquare, unforeseen } from './entered'

/** What's said about the student's last move. unchecked: the server couldn't be asked. */
type Verdict = Omit<Judged, 'result'> & {
  result: Judged['result'] | 'unchecked'
  /** The move it's about, when it was wrong. */
  tried?: string
}

/**
 * opening:  the position before the opponent's move, which is about to be played
 * solving:  waiting for the student
 * checking: their move isn't the puzzle's, so the engine is being asked about it
 * refused:  it won't do; it's on the board for a moment, then goes back
 * replying: it was right, and the opponent's answer is about to be played
 * playing:  a line that was entered before anything moved is being played out, as far as it's right
 * showing:  the solution is playing through
 * done:     it's over, and the solution can be stepped through
 */
type Status = 'opening' | 'solving' | 'checking' | 'refused' | 'replying' | 'playing' | 'showing' | 'done'

interface State {
  puzzle: TacticsPuzzle
  status: Status
  /** How many of the puzzle's moves are on the board. */
  ply: number
  /** A move of the student's own on top of them. One that finished the puzzle in place of its own last move stays, so
   * that looking back and coming forward again ends with theirs. */
  tried: string | null
  verdict: Verdict | null
  /** 0: none, 1: the idea, 2: the piece, 3: the move. */
  hint: number
  hinted: boolean
  /** The first answer: null until it's settled. */
  solved: boolean | null
  /** How long the first answer took. */
  seconds: number | null
  /** Looking at another position than the one to play from: an earlier one while solving, any of them once it's done. */
  view: number | null
  /** With `view`: a different move from there, and the answer to it, in place of the solution's. */
  aside: Aside | null
  /** How many of the aside's moves are on the board. */
  played: number
  /** The rest of the aside's moves are about to be played. */
  rolling: boolean
  /** Whether what's on the board got there by a move being made, which glides and makes a sound. Stepping doesn't. */
  glide: boolean
  /** It's being solved over again, after the answer that counted. */
  retried: boolean
  /** This go has had a wrong move, a hint or the solution. */
  slipped: boolean
  /** The line entered while the pieces stay where they are ("calculate first"), in UCI from their first move. It's kept
   * until it has been played out. */
  line: string[]
  /** The square a move of it is being entered from. */
  from: string | null
  /** Why the last thing entered isn't possible. */
  refusal: string | null
  /** This go is played one move at a time, whatever the switch says: they've had a hint. */
  oneByOne: boolean
  /** How many of the line's moves were the puzzle's, or as good. Null until one has been checked. */
  seen: number | null
  /** And that was all there is to find. */
  full: boolean
  /** Where the line left off, and they carry on a move at a time. */
  note: { text: string; unforeseen: boolean } | null
}

const fresh = (puzzle: TacticsPuzzle): State => ({
  puzzle, status: 'opening', ply: 0, tried: null, verdict: null, hint: 0, hinted: false, solved: null, seconds: null,
  view: null, aside: null, played: 0, rolling: false, glide: false, retried: false, slipped: false,
  line: [], from: null, refusal: null, oneByOne: false, seen: null, full: false, note: null,
})

/** Back at the position to play from. */
const LIVE = { view: null, aside: null, played: 0, rolling: false }
/** The same because a move is going on the board. */
const MOVED = { ...LIVE, glide: true }
/** Nothing being entered any more. */
const ENTERED = { line: [], from: null, refusal: null }
/** Between the moves of an aside (ms). */
const ROLL = 650

/** How long things stay on the board (ms). A run is about speed, so it hurries. */
const PACE = {
  practice: { opening: 550, replying: 380, playing: 850, refused: 850, showing: 750, together: 900 },
  run: { opening: 320, replying: 240, playing: 850, refused: 550, showing: 1100, together: 500 },
}

/** Before the first move of a line that's played out: they've just asked for it (ms). */
const FIRST = 300
const SHORT = { text: 'That’s right as far as it goes. Now finish it off.', unforeseen: false }

/** Entering a line. Nothing here says whether any of it is right. */
export interface Entry {
  line: string[]
  from: string | null
  refusal: string | null
  /** A square was tapped or typed: where a move goes from, then where it goes to. */
  tap: (square: string) => void
  /** Take back the last thing entered: the square a move goes from, or else the last move. */
  undo: () => void
  clear: () => void
  /** What the pawn in the last move becomes (q, r, b or n). Null when it isn't a promotion. */
  promote: ((piece: string) => void) | null
  /** Compare it with the puzzle, and play it out. */
  check: () => void
}

export interface Solver {
  status: Status
  board: BoardProps
  verdict: Verdict | null
  hint: number
  solved: boolean | null
  hinted: boolean
  /** How long the first answer took. */
  seconds: number | null
  retried: boolean
  slipped: boolean
  /** Which of the student's moves they're looking for, from 0, and how many there are. */
  answer: number
  answers: number
  /** How many of the puzzle's moves are showing. */
  shown: number
  /** How many moves are on the board, the puzzle's and any others, and how many there can be: for `step`. */
  at: number
  reach: number
  /** What's showing after them in place of the solution, if anything. */
  aside: Aside | null
  /** Still solving, but looking at another position than the one to play from: the board waits until they're back. */
  lookingBack: boolean
  /** A line is being entered, and the pieces stay where they are. */
  entry: Entry | null
  /** The line that's being played out, and how many of its moves have been right so far. */
  playing: { line: string[]; seen: number } | null
  /** Where a line that was played out left off. */
  note: State['note']
  /** How much of the solution was entered before anything moved, this go: `seen` of its `of` moves, replies included. */
  foreseen: { seen: number; of: number; full: boolean } | null
  play: (uci: string) => void
  /** The next step of the hint, starting at `from` (2 to go straight to the piece). */
  giveHint: (from?: number) => void
  showSolution: () => void
  /** While the solution is playing: straight to the end of it. */
  skip: () => void
  /** After a wrong move, while solving: play it again, with the answer to it. Null when there's nothing to show. */
  showReply: (() => void) | null
  /** Once it's done: solve it over again. The first answer still stands. */
  retry: () => void
  /** Once it's done: show the board after `ply` of the puzzle's moves, and then `aside`, if there is one. */
  look: (ply: number, aside?: Aside) => void
  /** Go to the board after `to` of the moves that led here: while solving only the ones played so far, and past the
   * last of them is the position to play from. */
  step: (to: number) => void
}

/**
 * One puzzle on the board. `onAnswer` is called once, when the first answer is settled: at the first wrong move, when
 * the solution is asked for, or when the last move is found. In a run (`pace: 'run'`) a wrong move ends the puzzle: the
 * right one is drawn on the board, which stays where it was, and the solution can be stepped through from there.
 * `onDone` is called when it's over. With `walk` (why the solution works), looking
 * back at a move marks the squares it's about and draws what it threatens. With `calculate` the student enters a whole
 * line first, on a board that stands still: see Entry.
 */
export function usePuzzle(
  puzzle: TacticsPuzzle,
  { pace, walk = null, calculate = false, onAnswer, onDone }: {
    pace: keyof typeof PACE
    calculate?: boolean
    walk?: Walk | null
    onAnswer: (puzzle: TacticsPuzzle, answer: Answer) => void
    onDone?: (puzzle: TacticsPuzzle, solved: boolean) => void
  },
): Solver {
  const [kept, setKept] = useState<State>(() => fresh(puzzle))
  // A new puzzle starts over at once, without a frame of the old one's state.
  const state = kept.puzzle === puzzle ? kept : fresh(puzzle)
  if (state !== kept) setKept(state)
  const times = PACE[pace]
  const last = puzzle.moves.length

  const started = useRef(0)
  // The clock stands still while a line they've entered is played out.
  const stopped = useRef<number | null>(null)
  const asking = useRef<AbortController | null>(null)
  // The latest of each, for the timers.
  const call = useRef({ onAnswer, onDone })
  call.current = { onAnswer, onDone }
  const told = useRef<{ answered: TacticsPuzzle | null; done: TacticsPuzzle | null }>({ answered: null, done: null })

  const change = (next: Partial<State>) =>
    setKept((now) => (now.puzzle === puzzle ? { ...now, ...next } : now))

  /** The first answer is the one that counts; later ones don't change it. */
  const settle = (solved: boolean, { hinted = state.hinted, calculated = false } = {}) => {
    if (told.current.answered === puzzle) return
    told.current.answered = puzzle
    const seconds = Math.max(0, Math.min(86400, Math.round(((stopped.current ?? performance.now()) - started.current) / 100) / 10))
    change({ solved, seconds })
    // A puzzle with one move to find has no line to hold in the head, so finding it isn't "calculated".
    const whole = calculated && last > 2
    call.current.onAnswer(puzzle, { solved, hinted, seconds, ...(whole && { calculated: whole }) })
  }

  // The moves that play by themselves, one step at a time.
  useEffect(() => {
    if (state.status === 'solving' && stopped.current !== null) {
      started.current += performance.now() - stopped.current
      stopped.current = null
    }
    if (state.status === 'solving' || state.status === 'checking') return
    if (state.status === 'done') {
      if (told.current.done === puzzle) return
      told.current.done = puzzle
      call.current.onDone?.(puzzle, state.solved ?? false)
      return
    }
    const timer = setTimeout(() => {
      switch (state.status) {
        case 'opening':
          started.current = performance.now()
          stopped.current = null
          change({ ...MOVED, status: 'solving', ply: 1 })
          break
        case 'replying':
          change({ ...MOVED, status: 'solving', ply: state.ply + 1, hint: 0 })
          break
        case 'refused':
          if (pace === 'run' && state.verdict?.result === 'wrong') change({ status: 'showing', tried: null })
          else change({ ...ENTERED, status: 'solving', tried: null })
          break
        case 'playing':
          playOut()
          break
        case 'showing':
          if (pace === 'run' || state.ply >= last) change({ status: 'done' })
          else change({ ...MOVED, ply: state.ply + 1 })
      }
    }, state.status === 'playing' && state.ply === 1 ? FIRST : times[state.status])
    return () => clearTimeout(timer)
  }, [puzzle, state.status, state.ply])
  // An aside opens on its first move, and the answer follows.
  useEffect(() => {
    if (!state.rolling || !state.aside) return
    const { played, aside } = state
    const timer = setTimeout(() => change({ played: played + 1, rolling: played + 1 < aside.moves.length, glide: true }), ROLL)
    return () => clearTimeout(timer)
  }, [puzzle, state.rolling, state.aside, state.played])
  // A new puzzle, or leaving the page: the answer to the last question isn't wanted any more.
  useEffect(() => () => asking.current?.abort(), [puzzle])

  const position = (): Chess => gameFrom(puzzle.moves.slice(0, state.ply), puzzle.fen)

  /** The puzzle's own move, or one just as good, has been played. */
  const accept = (also: Partial<State> = {}, calculated = false) => {
    const ply = state.ply + 1
    const over = ply >= last
    change({ ...MOVED, ...ENTERED, tried: null, verdict: null, hint: 0, note: null, ...also, ply: also.tried ? state.ply : ply, status: over ? 'done' : 'replying' })
    if (over) settle(true, { calculated })
  }

  // The line is entered from the first position only. Once it has been checked and something has moved, or they've had a
  // hint, it's one move at a time.
  const entering = calculate && state.status === 'solving' && state.ply === 1 && !state.oneByOne

  const play = async (uci: string) => {
    if (state.status !== 'solving') return
    // A move can only be played from where the puzzle is.
    if (state.view !== null) return change({ ...LIVE, glide: false })
    if (entering) return
    if (uci === puzzle.moves[state.ply]) return accept()
    await judge(uci)
  }

  /** A move of the student's that isn't the puzzle's: played on the board, or the next in the line they entered. */
  const judge = async (uci: string) => {
    const entered = state.status === 'playing'
    // What it means for the line if the move will do, and it ends the puzzle or doesn't.
    const seen = entered ? { seen: state.ply } : {}
    const full = entered ? { seen: state.ply, full: true } : {}
    const game = position()
    game.move(toMove(uci))
    // Checkmate is checkmate, whichever way it's done.
    if (game.isCheckmate()) {
      change({ ...MOVED, ...ENTERED, ...full, tried: uci, verdict: null, hint: 0, note: null, status: 'done' })
      settle(true, { calculated: entered })
      return
    }
    const controller = new AbortController()
    asking.current?.abort()
    asking.current = controller
    change({ ...MOVED, status: 'checking', tried: uci, verdict: null, note: null })
    let verdict: Verdict
    try {
      verdict = await tactics.check(puzzle.id, (state.ply - 1) / 2, uci, controller.signal)
    } catch {
      if (controller.signal.aborted) return
      // A line that hasn't got anywhere yet is still there to be checked again.
      change({ ...(state.ply > 1 && ENTERED), status: 'solving', tried: null, verdict: { result: 'unchecked', text: 'The engine isn’t answering. That one doesn’t count, so try it again.', reply: null } })
      return
    }
    if (controller.signal.aborted) return
    if (verdict.result === 'right') {
      if (state.ply + 1 >= last) return accept({ ...full, tried: uci, verdict }, entered)
      // Just as good, but the puzzle goes on from its own move, so that's what goes on the board next.
      change({ ...seen, verdict })
      setTimeout(() => !controller.signal.aborted && accept({ ...seen, verdict }), times.together)
      return
    }
    const wrong = verdict.result === 'wrong'
    change({ status: 'refused', verdict: { ...verdict, tried: uci }, slipped: state.slipped || wrong })
    if (wrong) settle(false)
  }

  /** The next move of the line they entered: theirs, or the reply they expected. It stops where the two part. */
  const playOut = () => {
    const { seen, ends } = compareLine(puzzle.moves, state.line)
    const i = state.ply - 1
    const ply = state.ply + 1
    if (i < seen) {
      if (ply >= last) {
        change({ ...MOVED, ...ENTERED, ply, status: 'done', seen: ply - 1, full: true })
        settle(true, { calculated: true })
        return
      }
      // It ended with a reply, so it's their move already.
      const theirs = ends === 'short' && ply - 1 === seen && ply % 2 === 1
      change({ ...MOVED, ply, seen: ply - 1, ...(theirs ? { ...ENTERED, status: 'solving', note: SHORT } : { status: 'playing' }) })
    } else if (ends === 'mine') {
      void judge(state.line[i])
    } else {
      const note = ends === 'reply' ? { text: unforeseen(puzzle, state.line, i), unforeseen: true } : SHORT
      change({ ...MOVED, ...ENTERED, ply, status: 'solving', note })
    }
  }

  /** Quietly back to the position to play from, if they're looking at another. */
  const back = state.view === null ? {} : { ...LIVE, glide: false }

  const giveHint = (from = 1) => {
    if (state.status !== 'solving' || state.hint >= 3) return
    const hint = Math.max(from, state.hint + 1)
    // How the first answer went is what's kept.
    change({ ...back, ...ENTERED, oneByOne: true, hint, hinted: state.retried ? state.hinted : true, slipped: true, verdict: null })
    if (hint === 3) settle(false, { hinted: true })
  }

  const showSolution = () => {
    if (state.status !== 'solving' && state.status !== 'refused') return
    settle(false)
    change({ ...back, ...ENTERED, status: 'showing', note: null, tried: null, verdict: null, hint: 0, slipped: true })
  }

  /** A miss in a run is over where it stood: the right move is drawn, and none of the solution is played. */
  const stoodStill = pace === 'run' && state.status === 'done' && state.solved === false && state.ply < last

  const skip = () => {
    if (state.status !== 'showing') return
    // In a run the right move is drawn, not played.
    change(pace === 'run' ? { status: 'done' } : { ...LIVE, status: 'done', ply: last, glide: false })
  }

  const wrong = state.status === 'solving' && state.verdict?.result === 'wrong' ? state.verdict : null
  const showReply = wrong?.tried && wrong.reply
    ? () => open({ text: wrong.text, at: state.ply, moves: [wrong.tried!, wrong.reply!] })
    : null

  const retry = () => {
    if (state.status !== 'done') return
    const { solved, hinted, seconds } = state
    change({ ...fresh(puzzle), solved, hinted, seconds, retried: true })
  }

  /** Put another line on the board, starting with its first move. */
  const open = (aside: Aside) =>
    change({ view: aside.at, aside, played: Math.min(1, aside.moves.length), rolling: aside.moves.length > 1, glide: false })

  const look = (ply: number, aside?: Aside) => {
    if (state.status !== 'done') return
    if (aside) open(aside)
    else change({ ...LIVE, view: Math.max(0, Math.min(last, ply)), glide: false })
  }

  const step = (to: number) => {
    if (state.status === 'showing') {
      if (to > at) skip()
      return
    }
    if (state.status !== 'solving' && state.status !== 'done') return
    const { aside } = state
    if (aside && to > aside.at && (state.status === 'done' || to <= aside.at + aside.moves.length)) {
      change({ played: Math.min(to - aside.at, aside.moves.length), rolling: false, glide: false })
      return
    }
    if (stoodStill) {
      // None of the solution was played, so every position of it is one to look at. The one it was missed from has the
      // right move drawn on it.
      const view = Math.max(0, Math.min(last, to))
      change({ ...LIVE, view: view === state.ply ? null : view, glide: false })
      return
    }
    // Forward to the end is back where they left it, which may be a last move of their own.
    const live = to >= (state.status === 'solving' ? state.ply : last)
    change({ ...LIVE, view: live ? null : Math.max(0, to), glide: false })
  }

  /** The position the line has reached, out of sight. */
  const ahead = useMemo(() => (entering ? reached(puzzle, state.line) : null), [puzzle, entering, state.line])
  const live = state.view === null
  const entry: Entry | null = ahead && {
    line: state.line,
    from: state.from,
    refusal: state.refusal,
    tap: (square) => {
      const { from, uci, refusal = null } = tapSquare(ahead, state.from, square, state.line.length > 0)
      change({ ...back, from, refusal, line: uci ? [...state.line, uci] : state.line })
    },
    // Taking back what isn't in sight would be a surprise, so looking back only comes to an end.
    undo: () => change(!live ? back : { from: null, refusal: null, line: state.from ? state.line : state.line.slice(0, -1) }),
    clear: () => change({ ...back, ...ENTERED }),
    promote: state.line.at(-1)?.[4]
      ? (piece) => change({ line: [...state.line.slice(0, -1), state.line.at(-1)!.slice(0, 4) + piece] })
      : null,
    check: () => {
      if (!state.line.length) return
      stopped.current = performance.now()
      change({ ...LIVE, status: 'playing', from: null, refusal: null, verdict: null, note: null, seen: 0, full: false })
    },
  }
  const checked = ['playing', 'checking', 'refused'].includes(state.status) && state.line.length > 0

  const shown = state.view ?? state.ply
  const beyond = state.aside?.moves.slice(0, state.played) ?? (state.tried && state.view === null ? [state.tried] : [])
  const at = shown + beyond.length
  const game = useMemo(
    () => gameFrom([...puzzle.moves.slice(0, shown), ...beyond], puzzle.fen),
    [puzzle, shown, beyond.join()],
  )
  const reach = () => {
    // While solving, one step past the end of an aside is the puzzle again.
    if (state.aside) return state.aside.at + state.aside.moves.length + (state.status === 'done' ? 0 : 1)
    return state.status === 'done' || state.status === 'showing' ? last : state.ply
  }
  const move = beyond.at(-1) ?? (shown > 0 ? puzzle.moves[shown - 1] : null)
  const lookingBack = state.status !== 'done' && state.view !== null
  const wanted = state.status === 'done' || lookingBack ? null : puzzle.moves[state.ply]
  // The right move stays drawn for as long as a missed puzzle of a run is on the board.
  const revealed = state.view === null && ((pace === 'run' && state.status === 'showing') || stoodStill) ? puzzle.moves[state.ply] : null
  const drawn = revealed ?? (state.hint === 3 ? wanted : null)
  const marks: Record<string, Mark> = {}
  if (state.status === 'refused' && state.tried) marks[squaresOf(state.tried).to] = state.verdict?.result === 'wrong' ? 'bad' : 'info'
  // A right move of the student's is green for a moment, and the last one stays green.
  const theirs = beyond.length > 0 || (shown > 0 && shown % 2 === 0) || state.status === 'playing'
  const right = state.status === 'replying' || (state.status === 'playing' && shown > 1) || (state.status === 'done' && state.view === null)
  if (move && theirs && right && !(pace === 'run' && state.solved === false)) marks[squaresOf(move).to] = 'good'
  // The reply that came in place of the one they expected.
  if (move && live && state.status === 'solving' && state.note?.unforeseen) marks[squaresOf(move).to] = 'info'
  if (entry && live && state.from) marks[state.from] = 'chosen'
  // Looking at a move of the solution: the squares its explanation talks about, and what it threatens.
  const about = state.status === 'done' && !beyond.length ? walk?.steps[shown - 1] : undefined
  for (const square of about?.squares ?? []) {
    if (!move || (square !== squaresOf(move).from && square !== squaresOf(move).to)) marks[square] ??= 'info'
  }
  const threats = (about?.arrows ?? []).map(([startSquare, endSquare]) => (
    { startSquare, endSquare, color: about?.mine ? BEST_ARROW : THREAT_ARROW }
  ))

  // Two arrows between the same squares would lie on top of each other, so only the later one is drawn.
  const entered = (entry && live ? state.line : []).flatMap((uci, i, all) => (
    all.slice(i + 1).some((later) => later.slice(0, 4) === uci.slice(0, 4)) ? []
      : [{ startSquare: squaresOf(uci).from, endSquare: squaresOf(uci).to, color: i % 2 === 0 ? MOVE_ARROW : THREAT_ARROW }]
  ))

  return {
    status: state.status,
    verdict: state.verdict,
    hint: state.hint,
    solved: state.solved,
    hinted: state.hinted,
    seconds: state.seconds,
    retried: state.retried,
    slipped: state.slipped,
    answer: Math.max(0, Math.floor((state.ply - 1) / 2)),
    answers: last / 2,
    shown,
    at,
    reach: reach(),
    aside: state.aside,
    lookingBack,
    entry,
    playing: checked ? { line: state.line, seen: state.seen ?? 0 } : null,
    note: state.note,
    foreseen: state.seen === null ? null : { seen: state.seen, of: last - 1, full: state.full },
    play: (uci) => void play(uci),
    giveHint,
    showSolution,
    skip,
    showReply,
    retry,
    look,
    step,
    board: {
      game,
      orientation: puzzle.side,
      interactive: state.status === 'solving' && !lookingBack && !entry,
      userColor: puzzle.side === 'white' ? 'w' : 'b',
      lastMove: move ? squaresOf(move) : null,
      badge: null,
      marks,
      highlight: wanted && state.hint >= 2 ? squaresOf(wanted).from : null,
      arrows:
        drawn
          ? [{ startSquare: squaresOf(drawn).from, endSquare: squaresOf(drawn).to, color: BEST_ARROW }]
          : entry ? entered : threats,
      onMove: (uci) => void play(uci),
      // Touching the board while looking back returns to the puzzle.
      onSquare: lookingBack ? () => step(Infinity) : entry?.tap,
      // A new puzzle appears; it doesn't rearrange itself out of the last one. Looking back is quiet too.
      animate: state.status !== 'opening' && state.glide,
    },
  }
}
