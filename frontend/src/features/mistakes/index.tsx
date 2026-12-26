import { Chess } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import type { Level } from '../../api'
import { BEST_ARROW, MOVE_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { squaresOf } from '../../board/game'
import type { BoardPreview } from '../../board/moveRefs'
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
  useEffect(() => puzzles.refresh(), [])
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
  const board: BoardProps =
    preview && previewed
      ? {
          game: previewed, orientation: preview.orientation ?? colour, interactive: false, userColor: 'w',
          lastMove: { from: preview.from, to: preview.to }, badge: null, onMove: () => {}, caption: preview.label, animate: false,
          arrows: preview.played ? [] : [{ startSquare: preview.from, endSquare: preview.to, color: MOVE_ARROW }],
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
      />
    </BoardStage>
  )
}
