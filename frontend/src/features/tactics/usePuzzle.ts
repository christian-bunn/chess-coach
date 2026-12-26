import { useEffect, useMemo, useRef, useState } from 'react'
import type { Chess } from 'chess.js'
import type { BoardProps, Mark } from '../../board/Board'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import { gameFrom, squaresOf, toMove } from '../../board/game'
import type { Aside, Walk } from '../../board/walk'
import { tactics, type Answer, type TacticsPuzzle, type Verdict as Judged } from './api'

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
 * showing:  the solution is playing through
 * done:     it's over, and the solution can be stepped through
 */
type Status = 'opening' | 'solving' | 'checking' | 'refused' | 'replying' | 'showing' | 'done'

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
}

const fresh = (puzzle: TacticsPuzzle): State => ({
  puzzle, status: 'opening', ply: 0, tried: null, verdict: null, hint: 0, hinted: false, solved: null, seconds: null,
  view: null, aside: null, played: 0, rolling: false, glide: false, retried: false, slipped: false,
})

/** Back at the position to play from. */
const LIVE = { view: null, aside: null, played: 0, rolling: false }
/** The same because a move is going on the board. */
const MOVED = { ...LIVE, glide: true }
/** Between the moves of an aside (ms). */
const ROLL = 650

/** How long things stay on the board (ms). A run is about speed, so it hurries. */
const PACE = {
  practice: { opening: 550, replying: 380, refused: 850, showing: 750, together: 900 },
  run: { opening: 320, replying: 240, refused: 550, showing: 1100, together: 500 },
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
 * right one is shown for a moment. `onDone` is called when it's over. With `walk` (why the solution works), looking
 * back at a move marks the squares it's about and draws what it threatens.
 */
export function usePuzzle(
  puzzle: TacticsPuzzle,
  { pace, walk = null, onAnswer, onDone }: {
    pace: keyof typeof PACE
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
  const asking = useRef<AbortController | null>(null)
  // The latest of each, for the timers.
  const call = useRef({ onAnswer, onDone })
  call.current = { onAnswer, onDone }
  const told = useRef<{ answered: TacticsPuzzle | null; done: TacticsPuzzle | null }>({ answered: null, done: null })

  const change = (next: Partial<State>) =>
    setKept((now) => (now.puzzle === puzzle ? { ...now, ...next } : now))

  /** The first answer is the one that counts; later ones don't change it. */
  const settle = (solved: boolean, hinted = state.hinted) => {
    if (told.current.answered === puzzle) return
    told.current.answered = puzzle
    const seconds = Math.max(0, Math.min(86400, Math.round((performance.now() - started.current) / 100) / 10))
    change({ solved, seconds })
    call.current.onAnswer(puzzle, { solved, hinted, seconds })
  }

  // The moves that play by themselves, one step at a time.
  useEffect(() => {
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
          change({ ...MOVED, status: 'solving', ply: 1 })
          break
        case 'replying':
          change({ ...MOVED, status: 'solving', ply: state.ply + 1, hint: 0 })
          break
        case 'refused':
          if (pace === 'run' && state.verdict?.result === 'wrong') change({ status: 'showing', tried: null })
          else change({ status: 'solving', tried: null })
          break
        case 'showing':
          if (pace === 'run' || state.ply >= last) change({ status: 'done' })
          else change({ ...MOVED, ply: state.ply + 1 })
      }
    }, times[state.status])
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
  const accept = (also: Partial<State> = {}) => {
    const ply = state.ply + 1
    const over = ply >= last
    change({ ...MOVED, tried: null, verdict: null, hint: 0, ...also, ply: also.tried ? state.ply : ply, status: over ? 'done' : 'replying' })
    if (over) settle(true)
  }

  const play = async (uci: string) => {
    if (state.status !== 'solving') return
    // A move can only be played from where the puzzle is.
    if (state.view !== null) return change({ ...LIVE, glide: false })
    if (uci === puzzle.moves[state.ply]) return accept()
    const game = position()
    game.move(toMove(uci))
    // Checkmate is checkmate, whichever way it's done.
    if (game.isCheckmate()) {
      change({ ...MOVED, tried: uci, verdict: null, hint: 0, status: 'done' })
      settle(true)
      return
    }
    const controller = new AbortController()
    asking.current?.abort()
    asking.current = controller
    change({ ...MOVED, status: 'checking', tried: uci, verdict: null })
    let verdict: Verdict
    try {
      verdict = await tactics.check(puzzle.id, (state.ply - 1) / 2, uci, controller.signal)
    } catch {
      if (controller.signal.aborted) return
      change({ status: 'solving', tried: null, verdict: { result: 'unchecked', text: 'The engine isn’t answering. That one doesn’t count, so try it again.', reply: null } })
      return
    }
    if (controller.signal.aborted) return
    if (verdict.result === 'right') {
      if (state.ply + 1 >= last) return accept({ tried: uci, verdict })
      // Just as good, but the puzzle goes on from its own move, so that's what goes on the board next.
      change({ verdict })
      setTimeout(() => !controller.signal.aborted && accept({ verdict }), times.together)
      return
    }
    const wrong = verdict.result === 'wrong'
    change({ status: 'refused', verdict: { ...verdict, tried: uci }, slipped: state.slipped || wrong })
    if (wrong) settle(false)
  }

  /** Quietly back to the position to play from, if they're looking at another. */
  const back = state.view === null ? {} : { ...LIVE, glide: false }

  const giveHint = (from = 1) => {
    if (state.status !== 'solving' || state.hint >= 3) return
    const hint = Math.max(from, state.hint + 1)
    // How the first answer went is what's kept.
    change({ ...back, hint, hinted: state.retried ? state.hinted : true, slipped: true, verdict: null })
    if (hint === 3) settle(false, true)
  }

  const showSolution = () => {
    if (state.status !== 'solving' && state.status !== 'refused') return
    settle(false)
    change({ ...back, status: 'showing', tried: null, verdict: null, hint: 0, slipped: true })
  }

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
    // Forward to the end is back where they left it, which may be a last move of their own.
    const live = to >= (state.status === 'solving' ? state.ply : last)
    change({ ...LIVE, view: live ? null : Math.max(0, to), glide: false })
  }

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
  const revealed = pace === 'run' && state.status === 'showing'
  const marks: Record<string, Mark> = {}
  if (state.status === 'refused' && state.tried) marks[squaresOf(state.tried).to] = state.verdict?.result === 'wrong' ? 'bad' : 'info'
  // A right move of the student's is green for a moment, and the last one stays green.
  const theirs = beyond.length > 0 || (shown > 0 && shown % 2 === 0)
  const right = state.status === 'replying' || (state.status === 'done' && state.view === null)
  if (move && theirs && right && !(pace === 'run' && state.solved === false)) marks[squaresOf(move).to] = 'good'
  // Looking at a move of the solution: the squares its explanation talks about, and what it threatens.
  const about = state.status === 'done' && !beyond.length ? walk?.steps[shown - 1] : undefined
  for (const square of about?.squares ?? []) {
    if (!move || (square !== squaresOf(move).from && square !== squaresOf(move).to)) marks[square] ??= 'info'
  }
  const threats = (about?.arrows ?? []).map(([startSquare, endSquare]) => (
    { startSquare, endSquare, color: about?.mine ? BEST_ARROW : THREAT_ARROW }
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
      interactive: state.status === 'solving' && !lookingBack,
      userColor: puzzle.side === 'white' ? 'w' : 'b',
      lastMove: move ? squaresOf(move) : null,
      badge: null,
      marks,
      highlight: wanted && state.hint >= 2 ? squaresOf(wanted).from : null,
      arrows:
        wanted && (state.hint === 3 || revealed)
          ? [{ startSquare: squaresOf(wanted).from, endSquare: squaresOf(wanted).to, color: BEST_ARROW }]
          : threats,
      onMove: (uci) => void play(uci),
      // Touching the board while looking back returns to the puzzle.
      onSquare: lookingBack ? () => step(Infinity) : undefined,
      // A new puzzle appears; it doesn't rearrange itself out of the last one. Looking back is quiet too.
      animate: state.status !== 'opening' && state.glide,
    },
  }
}
