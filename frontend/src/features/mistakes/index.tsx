import { Chess } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import type { Level } from '../../api'
import { BEST_ARROW, MOVE_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps, Mark } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import type { BoardPreview } from '../../board/moveRefs'
import type { WalkView } from '../../board/Walkthrough'
import { useApp } from '../../state'
import { playApi } from '../play/api'
import { useCoachGame } from '../play/useCoachGame'
import { PuzzlePanel } from './PuzzlePanel'

/** Puzzles from the student's own games, coming back until they're learned. */
export default function MistakesPage() {
  const { mistakes: puzzles, coach, levels } = useApp()
  // A solved puzzle played on is a graded game of its own, so the game in Play isn't touched.
  const played = useCoachGame(puzzles.refresh)
  const [preview, setPreview] = useState<BoardPreview | null>(null)
  // A move of the explanation that's been chosen to look at, in place of the puzzle.
  const [view, setView] = useState<WalkView | null>(null)
  useEffect(() => puzzles.refresh(), [])
  useEffect(() => setView(null), [puzzles.puzzle?.id, puzzles.status, puzzles.playOn])
  // Who to play a solved puzzle on against, if there's been no game yet: the bot that suits the student's rating.
  const [suggested, setSuggested] = useState<Level | null>(null)
  useEffect(() => {
    playApi.suggested().then(setSuggested, () => {})
  }, [])

  useEffect(() => {
    const solved = puzzles.puzzle
    const level = coach.level ?? suggested ?? levels[0]
    if (!puzzles.playOn || !solved || !level) return
    played.actions.playOnFrom(
      puzzles.playOn, solved.color, level, 'graded', `Playing on from the puzzle against ${level.name} (about ${level.elo}).`,
    )
    // Only when a new line to play on from comes in.
  }, [puzzles.playOn])

  const playingOn = puzzles.playOn !== null && played.phase !== 'setup'
  const previewed = useMemo(() => (preview ? new Chess(preview.fen) : null), [preview])
  const colour = puzzles.puzzle?.color ?? 'white'
  const last = played.plies.at(-1)
  const b = puzzles.board
  // The explanation's line as far as the move being looked at, or as far as a different move and the answer to it.
  const looking = useMemo(() => {
    const walk = puzzles.why
    if (!view || !walk || !puzzles.puzzle) return null
    const line = walk.steps.map((s) => s.uci)
    const step = view.aside ? undefined : walk.steps.find((s) => s.ply === view.ply)
    const moves = view.aside ? [...line.slice(0, view.aside.at), ...view.aside.moves] : step ? line.slice(0, step.ply + 1) : null
    if (!moves?.length) return null
    const lastMove = squaresOf(moves[moves.length - 1])
    const marks: Record<string, Mark> = {}
    for (const square of step?.squares ?? []) if (square !== lastMove.from && square !== lastMove.to) marks[square] = 'info'
    const arrows = (step?.arrows ?? []).map(([startSquare, endSquare]) => (
      { startSquare, endSquare, color: step?.mine ? BEST_ARROW : THREAT_ARROW }
    ))
    return { game: gameFrom([...puzzles.puzzle.moves, ...moves]), lastMove, marks, arrows }
  }, [view, puzzles.why, puzzles.puzzle])
  const board: BoardProps =
    preview && previewed
      ? {
          game: previewed, orientation: preview.orientation ?? colour, interactive: false, userColor: 'w',
          lastMove: { from: preview.from, to: preview.to }, badge: null, onMove: () => {}, animate: false,
          arrows: preview.played ? [] : [{ startSquare: preview.from, endSquare: preview.to, color: MOVE_ARROW }],
        }
      : looking && !playingOn
        ? {
            ...looking, orientation: colour, interactive: false, userColor: colour === 'white' ? 'w' : 'b',
            badge: null, onMove: () => {}, animate: false,
          }
      : playingOn
        ? {
            game: played.game, orientation: played.userColor, userColor: played.userColor === 'white' ? 'w' : 'b',
            interactive: played.phase === 'user', lastMove: last ? squaresOf(last.uci) : null, arrows: [], onMove: played.actions.playMove,
            badge: last?.grade ? { square: last.uci.slice(2, 4), classification: last.grade.classification } : null,
          }
        : {
            game: b?.game ?? new Chess(), orientation: colour, userColor: colour === 'white' ? 'w' : 'b',
            interactive: b?.interactive ?? false, lastMove: b?.lastMove ?? null, badge: b?.badge ?? null,
            arrows: b?.solution ? [{ startSquare: b.solution.from, endSquare: b.solution.to, color: BEST_ARROW }] : [],
            onMove: (uci) => void puzzles.play(uci),
          }
  const status =
    played.phase === 'over'
      ? (played.messages.findLast((m) => m.kind === 'over')?.text ?? 'The game is over.')
      : played.phase === 'bot'
        ? 'Your opponent is thinking…'
        : played.phase === 'grading'
          ? 'Checking your move…'
          : 'Your move.'
  return (
    <BoardStage title="Your mistakes" back={{ to: '/tactics', label: 'Tactics' }} board={board} taken={puzzles.puzzle !== null}>
      <PuzzlePanel
        summary={puzzles.summary}
        list={puzzles.list}
        puzzle={puzzles.puzzle}
        status={puzzles.status}
        attempt={puzzles.attempt}
        scheduled={puzzles.scheduled}
        loading={puzzles.loading}
        playOn={playingOn ? { plies: played.plies, status } : null}
        onNext={() => void puzzles.next()}
        onOpen={(id) => void puzzles.open(id)}
        onClose={puzzles.close}
        onTryAgain={puzzles.tryAgain}
        onShowSolution={puzzles.showSolution}
        onRemove={() => void puzzles.remove()}
        canPlayOn={puzzles.canPlayOn}
        onPlayOn={puzzles.startPlayOn}
        onPreview={setPreview}
        why={playingOn ? null : puzzles.why}
        view={view}
        onView={setView}
      />
    </BoardStage>
  )
}
