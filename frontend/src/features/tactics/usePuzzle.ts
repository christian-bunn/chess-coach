import { useEffect, useMemo, useRef, useState } from 'react'
import type { Chess } from 'chess.js'
import type { BoardProps, Mark } from '../../board/Board'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import { gameFrom, squaresOf, toMove } from '../../board/game'
import type { Aside, Walk } from '../../board/walk'
import { tactics, type Answer, type TacticsPuzzle, type Verdict as Judged } from './api'

/** What's said about the student's last move. unchecked: the server couldn't be asked. */
type Verdict = Omit<Judged, 'result'> & { result: Judged['result'] | 'unchecked' }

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
  /** A move of the student's own on top of them. */
  tried: string | null
  verdict: Verdict | null
  /** 0: none, 1: the idea, 2: the piece, 3: the move. */
  hint: number
  hinted: boolean
  /** The first answer: null until it's settled. */
  solved: boolean | null
  /** Looking at another position than the one to play from: an earlier one while solving, any of them once it's done. */
  view: number | null
  /** With `view`: a different move from there, and the answer to it, in place of the solution's. */
  aside: Aside | null
}

const fresh = (puzzle: TacticsPuzzle): State => ({
  puzzle, status: 'opening', ply: 0, tried: null, verdict: null, hint: 0, hinted: false, solved: null, view: null,
  aside: null,
})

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
  /** Which of the student's moves they're looking for, from 0, and how many there are. */
  answer: number
  answers: number
  /** How many of the puzzle's moves are showing. */
  shown: number
  /** How many of them can be shown: the ones played so far, or all of them once it's done. */
  reach: number
  /** What's showing after them in place of the solution, if anything. */
  aside: Aside | null
  /** Still solving, but looking back at an earlier position: the board waits until they come forward again. */
  lookingBack: boolean
  play: (uci: string) => void
  /** The next step of the hint, starting at `from` (2 to go straight to the piece). */
  giveHint: (from?: number) => void
  showSolution: () => void
  /** Show the board after `ply` of the puzzle's moves: any of them once it's done (and then `aside`, if there is one),
   * and while solving only the ones played so far. */
  look: (ply: number, aside?: Aside) => void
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
    change({ solved })
    const seconds = Math.max(0, Math.min(86400, Math.round((performance.now() - started.current) / 100) / 10))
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
          change({ status: 'solving', ply: 1 })
          break
        case 'replying':
          change({ status: 'solving', ply: state.ply + 1, hint: 0 })
          break
        case 'refused':
          if (pace === 'run' && state.verdict?.result === 'wrong') change({ status: 'showing', tried: null })
          else change({ status: 'solving', tried: null })
          break
        case 'showing':
          if (pace === 'run' || state.ply >= last) change({ status: 'done' })
          else change({ ply: state.ply + 1 })
      }
    }, times[state.status])
    return () => clearTimeout(timer)
  }, [puzzle, state.status, state.ply])
  // A new puzzle, or leaving the page: the answer to the last question isn't wanted any more.
  useEffect(() => () => asking.current?.abort(), [puzzle])

  const position = (): Chess => gameFrom(puzzle.moves.slice(0, state.ply), puzzle.fen)

  /** The puzzle's own move, or one just as good, has been played. */
  const accept = (also: Partial<State> = {}) => {
    const ply = state.ply + 1
    const over = ply >= last
    change({ tried: null, verdict: null, hint: 0, view: null, ...also, ply: also.tried ? state.ply : ply, status: over ? 'done' : 'replying' })
    if (over) settle(true)
  }

  const play = async (uci: string) => {
    if (state.status !== 'solving' || state.view !== null) return
    if (uci === puzzle.moves[state.ply]) return accept()
    const game = position()
    game.move(toMove(uci))
    // Checkmate is checkmate, whichever way it's done.
    if (game.isCheckmate()) {
      change({ tried: uci, verdict: null, hint: 0, status: 'done' })
      settle(true)
      return
    }
    const controller = new AbortController()
    asking.current?.abort()
    asking.current = controller
    change({ status: 'checking', tried: uci, verdict: null })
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
    change({ status: 'refused', verdict })
    if (verdict.result === 'wrong') settle(false)
  }

  const giveHint = (from = 1) => {
    if (state.status !== 'solving' || state.hint >= 3) return
    const hint = Math.max(from, state.hint + 1)
    change({ hint, hinted: true, verdict: null, view: null })
    if (hint === 3) settle(false, true)
  }

  const showSolution = () => {
    if (state.status !== 'solving' && state.status !== 'refused') return
    settle(false)
    change({ status: 'showing', tried: null, verdict: null, hint: 0, view: null })
  }

  const look = (ply: number, aside?: Aside) => {
    if (state.status === 'done') change({ tried: null, view: Math.max(0, Math.min(last, ply)), aside: aside ?? null })
    // While solving there's only the way they came: back as far as the start, and forward to where they are.
    else if (state.status === 'solving') change({ view: ply >= state.ply ? null : Math.max(0, ply) })
  }

  const shown = state.view ?? state.ply
  const beyond = state.aside?.moves ?? (state.tried ? [state.tried] : [])
  const game = useMemo(
    () => gameFrom([...puzzle.moves.slice(0, shown), ...beyond], puzzle.fen),
    [puzzle, shown, state.aside, state.tried],
  )
  const move = beyond.at(-1) ?? (shown > 0 ? puzzle.moves[shown - 1] : null)
  const lookingBack = state.status !== 'done' && state.view !== null
  const wanted = state.status === 'done' || lookingBack ? null : puzzle.moves[state.ply]
  const revealed = pace === 'run' && state.status === 'showing'
  const marks: Record<string, Mark> = {}
  if (state.status === 'refused' && state.tried) marks[squaresOf(state.tried).to] = state.verdict?.result === 'wrong' ? 'bad' : 'info'
  // A right move of the student's is green for a moment, and the last one stays green.
  const theirs = state.tried !== null || (shown > 0 && shown % 2 === 0)
  const right = state.status === 'replying' || (state.status === 'done' && state.view === null)
  if (move && theirs && right && !(pace === 'run' && state.solved === false)) marks[squaresOf(move).to] = 'good'
  // Looking at a move of the solution: the squares its explanation talks about, and what it threatens.
  const step = state.status === 'done' && !state.aside ? walk?.steps[shown - 1] : undefined
  for (const square of step?.squares ?? []) {
    if (!move || (square !== squaresOf(move).from && square !== squaresOf(move).to)) marks[square] ??= 'info'
  }
  const threats = (step?.arrows ?? []).map(([startSquare, endSquare]) => (
    { startSquare, endSquare, color: step?.mine ? BEST_ARROW : THREAT_ARROW }
  ))

  return {
    status: state.status,
    verdict: state.verdict,
    hint: state.hint,
    solved: state.solved,
    hinted: state.hinted,
    answer: Math.max(0, Math.floor((state.ply - 1) / 2)),
    answers: last / 2,
    shown,
    reach: state.status === 'done' ? last : state.ply,
    aside: state.aside,
    lookingBack,
    play: (uci) => void play(uci),
    giveHint,
    showSolution,
    look,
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
      // A new puzzle appears; it doesn't rearrange itself out of the last one. Looking back is quiet too.
      animate: state.status !== 'opening' && state.view === null,
    },
  }
}
