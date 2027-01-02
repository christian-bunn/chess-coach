import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Level } from '../../api'
import { BEST_ARROW, MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps, Mark } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import type { BoardPreview } from '../../board/moveRefs'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import type { WalkView } from '../../board/Walkthrough'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { playApi } from '../play/api'
import { useCoachGame } from '../play/useCoachGame'
import { useKeys } from '../tactics/useKeys'
import { PuzzlePanel } from './PuzzlePanel'
import '../tactics/tactics.css'
import './mistakes.css'

const LIST = '/tactics/mistakes'
const addressOf = (id: string) => `${LIST}/${id}`

/** Somewhere the arrow keys can go: after `back` moves of the game, a step of the explanation, or (with neither) the
 * position being played from. */
interface Spot {
  back: number | null
  view: WalkView | null
}
const LIVE: Spot = { back: null, view: null }

/** Puzzles from the student's own games, coming back until they're learned. The address says which one is open. */
export default function MistakesPage() {
  const { mistakes: puzzles, coach, levels, connection } = useApp()
  const { parts } = useRoute()
  const wanted = parts[2] ?? null
  const { puzzle, tried, playOn } = puzzles
  // A solved puzzle played on is a graded game of its own, so the game in Play isn't touched.
  const played = useCoachGame(puzzles.refresh)
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // What's being looked at in place of the live position. It never changes the puzzle, or the game played on from it.
  const [{ back, view }, setSpot] = useState<Spot>(LIVE)
  // Looking at a move snaps to it, silently; real moves glide.
  const [instant, setInstant] = useState(false)

  useEffect(() => {
    if (wanted === null) puzzles.close()
    // The one that's still open is as it was left: a look at the analysis board and back doesn't start it again.
    else if (puzzles.isOpen(wanted)) puzzles.refresh()
    else void puzzles.open(wanted)
  }, [wanted])
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
      // The game played on is this page's, so it ends with it.
      puzzles.stopPlayOn()
    }
  }, [])

  /** The next puzzle that's due, or the list if there are none. */
  const next = async () => {
    const found = await puzzles.next()
    if (found === undefined || !here.current) return
    // From one puzzle to the next, the browser's back button still goes to the list.
    navigate(found ? addressOf(found.id) : LIST, { replace: wanted !== null })
  }

  // Who to play a solved puzzle on against, if there's been no game yet: the bot that suits the student's rating.
  const [suggested, setSuggested] = useState<Level | null>(null)
  useEffect(() => {
    playApi.suggested().then(setSuggested, () => {})
  }, [])
  const level = coach.level ?? suggested ?? levels[0]
  // The line the game on the side was started from: it's the one to show once it's the line that was asked for.
  const [started, setStarted] = useState<string[] | null>(null)
  useEffect(() => {
    if (started === playOn) return
    // Giving the old game up also calls off whatever its opponent was thinking about.
    if (started) played.actions.resign()
    if (!playOn) setStarted(null)
    else if (puzzle && level) {
      played.actions.playOnFrom(
        playOn, puzzle.color, level, 'graded', `Playing on from the puzzle against ${level.name} (about ${level.elo}).`,
        puzzle.fen ?? null,
      )
      setStarted(playOn)
    }
  }, [playOn, level?.id])
  const playingOn = playOn !== null && started === playOn
  // The server is back: carry on from the move that didn't get through.
  useEffect(() => {
    if (connection > 0 && playingOn && played.phase === 'error') played.actions.retryFailed()
  }, [connection])

  // What the student was looking at makes way for an answer, another puzzle, or a game.
  useEffect(() => setSpot(LIVE), [puzzle?.id, puzzles.status, playOn])
  useEffect(() => setPreview(null), [puzzle?.id, puzzles.status, playOn])
  useEffect(() => setInstant(false), [puzzle?.id, played.plies.length])

  // Every position the arrows go through, in order. In a puzzle that's the game up to it, then the puzzle, and once it's
  // over the explanation. Playing on, it's the whole game.
  const walk = puzzles.finished && !playingOn ? puzzles.why : null
  const line = playingOn ? played.plies.map((p) => p.uci) : puzzle ? [...puzzle.moves, ...(tried ? [tried] : [])] : []
  const spots: Spot[] = line.map((_, ply) => ({ back: ply, view: null }))
  spots.push(LIVE)
  // The solution's first move is on the board already if it's what the student played.
  const alreadyShown = tried !== null && walk?.steps[0]?.uci === tried
  for (const step of walk?.steps ?? []) {
    if (step.ply > 0 || !alreadyShown) spots.push({ back: null, view: { ply: step.ply, aside: null } })
  }
  const lookingBack = back !== null && back < line.length ? back : null
  const viewedStep = view && walk?.steps.find((s) => (view.aside ? s.aside === view.aside : s.ply === view.ply))
  const viewedAt = viewedStep ? spots.findIndex((s) => s.view?.ply === viewedStep.ply) : -1
  const at = lookingBack ?? (viewedAt >= 0 ? viewedAt : line.length)
  const look = (spot: Spot) => {
    setInstant(true)
    setPreview(null)
    setSpot(spot)
  }
  const stepTo = (n: number) => look(spots[Math.max(0, Math.min(spots.length - 1, n))])
  useMoveKeys(
    puzzle && {
      back: () => stepTo(at - 1),
      forward: () => stepTo(at + 1),
      first: () => stepTo(0),
      last: () => stepTo(spots.length - 1),
    },
  )

  const startPlayOn = () => {
    setInstant(false)
    puzzles.startPlayOn()
  }
  const stopPlayOn = () => {
    setInstant(true)
    puzzles.stopPlayOn()
  }
  const hint = () => {
    if (!puzzles.canHint) return
    // The hint is about the puzzle, so that's what goes back on the board.
    if (lookingBack !== null) look(LIVE)
    void puzzles.giveHint()
  }

  // The panel's main button, for Enter and Space.
  const main = puzzles.loading
    ? null
    : !puzzle
      ? wanted === null && puzzles.summary?.due ? next : null
      : playingOn
        ? played.phase === 'error' ? played.actions.retryFailed : played.phase === 'over' ? next : null
        : puzzles.finished ? next : puzzles.canTryAgain ? puzzles.tryAgain : null
  const solving = puzzle !== null && !playingOn
  useKeys(main !== null, () => void main?.(), {
    others: solving ? { h: hint, s: puzzles.showSolution, r: puzzles.tryAgain } : {},
  })

  const previewed = useMemo(() => (preview ? new Chess(preview.fen) : null), [preview])
  const colour = puzzle?.color ?? 'white'
  const last = played.plies.at(-1)
  const b = puzzles.board
  const earlier = useMemo(() => {
    if (lookingBack === null) return null
    const moves = line.slice(0, lookingBack)
    const move = moves.at(-1)
    return { game: gameFrom(moves, puzzle?.fen), lastMove: move ? squaresOf(move) : null }
  }, [lookingBack, line.join(), puzzle?.fen])
  // The explanation's line as far as the move being looked at, or as far as a different move and the answer to it.
  const looking = useMemo(() => {
    if (!view || !walk || !puzzle) return null
    const uci = walk.steps.map((s) => s.uci)
    const step = view.aside ? undefined : walk.steps.find((s) => s.ply === view.ply)
    const moves = view.aside ? [...uci.slice(0, view.aside.at), ...view.aside.moves] : step ? uci.slice(0, step.ply + 1) : null
    if (!moves?.length) return null
    const lastMove = squaresOf(moves[moves.length - 1])
    const marks: Record<string, Mark> = {}
    for (const square of step?.squares ?? []) if (square !== lastMove.from && square !== lastMove.to) marks[square] = 'info'
    const arrows = (step?.arrows ?? []).map(([startSquare, endSquare]) => (
      { startSquare, endSquare, color: step?.mine ? BEST_ARROW : THREAT_ARROW }
    ))
    return { game: gameFrom([...puzzle.moves, ...moves], puzzle.fen), lastMove, marks, arrows }
  }, [view, walk, puzzle])

  const still = { interactive: false, userColor: colour === 'white' ? 'w' : 'b', badge: null, onMove: () => {}, animate: false } as const
  const earlierGrade = playingOn && lookingBack ? played.plies[lookingBack - 1]?.grade : null
  const board: BoardProps =
    preview && previewed
      ? {
          ...still, game: previewed, orientation: preview.orientation ?? colour, lastMove: { from: preview.from, to: preview.to },
          arrows: preview.played ? [] : [{ startSquare: preview.from, endSquare: preview.to, color: MOVE_ARROW }],
        }
      : earlier
        ? {
            ...still, ...earlier, orientation: colour, arrows: [],
            badge: earlierGrade ? { square: earlierGrade.uci.slice(2, 4), classification: earlierGrade.classification } : null,
          }
        : looking
          ? { ...still, ...looking, orientation: colour }
          : playingOn
            ? {
                game: played.game, orientation: played.userColor, userColor: played.userColor === 'white' ? 'w' : 'b',
                interactive: played.phase === 'user', lastMove: last ? squaresOf(last.uci) : null, arrows: [], animate: !instant,
                badge: last?.grade ? { square: last.uci.slice(2, 4), classification: last.grade.classification } : null,
                onMove: (uci) => {
                  setInstant(false)
                  played.actions.playMove(uci)
                },
              }
            : {
                game: b?.game ?? new Chess(), orientation: colour, userColor: colour === 'white' ? 'w' : 'b',
                interactive: b?.interactive ?? false, lastMove: b?.lastMove ?? null, badge: b?.badge ?? null, animate: !instant,
                arrows: b?.solution ? [{ startSquare: b.solution.from, endSquare: b.solution.to, color: BEST_ARROW }] : [],
                highlight: b?.highlight ?? null,
                onMove: (uci) => {
                  setInstant(false)
                  void puzzles.play(uci)
                },
              }
  const status =
    played.phase === 'over'
      ? (played.messages.findLast((m) => m.kind === 'over')?.text ?? 'The game is over.')
      : played.phase === 'error'
        ? `That didn't work. ${played.messages.findLast((m) => m.kind === 'error')?.text ?? ''}`
        : played.phase === 'bot'
          ? 'Your opponent is thinking…'
          : played.phase === 'grading'
            ? 'Checking your move…'
            : 'Your move.'
  return (
    <BoardStage
      title="Your mistakes" back={puzzle ? { to: LIST, label: 'All puzzles' } : { to: '/tactics', label: 'Tactics' }}
      board={board} taken={puzzle !== null && !puzzle.fen}
      idle={puzzle === null}
      under={puzzle && <StepButtons at={at} of={spots.length - 1} onStep={stepTo} />}
    >
      <PuzzlePanel
        puzzles={puzzles}
        opening={wanted !== null}
        playOn={
          playingOn
            ? {
                plies: played.plies, status, opponent: played.level?.name ?? 'your opponent', current: at - 1,
                over: played.phase === 'over',
                onSelect: (index) => stepTo(index + 1),
                onRetry: played.phase === 'error' ? played.actions.retryFailed : null,
                onStop: stopPlayOn,
              }
            : null
        }
        lookingBack={lookingBack !== null}
        onNext={() => void next()}
        onReload={() => void (wanted !== null && !puzzle ? puzzles.open(wanted) : next())}
        onOpen={(id) => navigate(addressOf(id))}
        onClose={() => navigate(LIST)}
        onHint={hint}
        onPlayOn={startPlayOn}
        onRemoved={() => here.current && navigate(LIST, { replace: true })}
        onPreview={(move) => {
          setInstant(true)
          setPreview(move)
        }}
        view={view}
        onView={(v) => look({ back: null, view: v })}
      />
    </BoardStage>
  )
}
