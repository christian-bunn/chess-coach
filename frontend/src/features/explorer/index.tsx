import { Chess } from 'chess.js'
import { useEffect } from 'react'
import { BEST_ARROW, MOVE_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { useApp } from '../../state'
import { isTyping } from '../../ui/keys'
import { OpeningsPanel } from './OpeningsPanel'
import { useOpenings } from './useOpenings'

/** Every named opening, to look through, practise and keep in a repertoire. */
export default function ExplorerPage() {
  const { playFrom } = useApp()
  const openings = useOpenings()
  const b = openings.board
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || !openings.line || openings.practice) return
      if (e.key === 'ArrowLeft') openings.step(openings.at - 1)
      else if (e.key === 'ArrowRight') openings.step(openings.at + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  return (
    <BoardStage
      title="Opening explorer"
      back={{ to: '/learn', label: 'Learn' }}
      taken={false}
      evaluation={openings.practice ? undefined : openings.evaluation}
      board={{
        game: b?.game ?? new Chess(),
        orientation: b?.orientation ?? 'white',
        interactive: b?.interactive ?? false,
        userColor: b?.userColor ?? 'w',
        lastMove: b?.lastMove ?? null,
        badge: null,
        arrows: b?.arrow
          ? [{ startSquare: b.arrow.from, endSquare: b.arrow.to, color: openings.practice ? BEST_ARROW : MOVE_ARROW }]
          : [],
        onMove: (uci) => (openings.practice ? openings.practiceMove(uci) : openings.explore(uci)),
      }}
    >
      <OpeningsPanel openings={openings} onPlayFrom={(moves, side, name) => playFrom({ moves, side, name, back: '/learn/explorer' })} />
    </BoardStage>
  )
}
