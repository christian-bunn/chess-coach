import { useEffect, useRef } from 'react'
import { BEST_ARROW, MOVE_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { StepButtons } from '../../board/StepButtons'
import { useMoveKeys } from '../../board/useMoveKeys'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { addressOf, askedFor } from './address'
import './explorer.css'
import { OpeningsPanel } from './OpeningsPanel'
import { useOpenings, type Place } from './useOpenings'

const LIST = '/learn/explorer'

/** What was on the board last. The address has its moves, but not which opening was picked or the side. */
let last: { address: string; place: Place } | null = null

/** Every named opening, to look through, practise and keep in a repertoire. */
export default function ExplorerPage() {
  const { playFrom } = useApp()
  const { query } = useRoute()
  const openings = useOpenings()
  const { board, line, path, at, side, practice, steps } = openings

  // A new address changes the board: a link, a reload, or the back button.
  const written = useRef<string | null>(null)
  useEffect(() => {
    const address = window.location.hash.slice(1)
    if (address === written.current) return
    written.current = null
    const asked = askedFor(query)
    if (!asked) openings.close()
    else if (last?.address === address) openings.open(last.place)
    else openings.openMoves(asked.moves, asked.at)
  }, [query])
  // And the address follows the board, once it's still. Opening something from the list is a step of its own, so the
  // back button returns to the list; the moves after that aren't.
  useEffect(() => {
    if (!line) return
    const address = addressOf(path, at)
    last = { address, place: { line, path, at, side } }
    const timer = setTimeout(() => {
      if (!window.location.hash.startsWith(`#${LIST}`)) return // already on the way to another page
      written.current = address
      navigate(address, { replace: window.location.hash.includes('?moves=') })
    }, 250)
    return () => clearTimeout(timer)
  }, [line, path, at, side])

  useMoveKeys(
    line && {
      back: () => steps.go(steps.at - 1),
      forward: () => steps.go(steps.at + 1),
      first: () => steps.go(0),
      last: () => steps.go(steps.of),
    },
  )
  return (
    <BoardStage
      title="Opening explorer"
      back={{ to: '/learn', label: 'Learn' }}
      taken={false}
      idle={!line}
      evaluation={practice ? undefined : openings.evaluation}
      board={{
        game: board.game,
        orientation: board.orientation,
        interactive: board.interactive,
        userColor: board.userColor,
        lastMove: board.lastMove,
        badge: null,
        arrows: board.arrow
          ? [{ startSquare: board.arrow.from, endSquare: board.arrow.to, color: practice ? BEST_ARROW : MOVE_ARROW }]
          : [],
        animate: openings.glide,
        onMove: (uci) => (practice ? openings.practiceMove(uci) : openings.explore(uci)),
      }}
      under={line && <StepButtons at={steps.at} of={steps.of} onStep={steps.go} />}
    >
      <OpeningsPanel
        openings={openings}
        onClose={() => {
          openings.close()
          navigate(LIST)
        }}
        onPlayFrom={(moves, side, name) => playFrom({ moves, side, name, back: addressOf(path, at) })}
      />
    </BoardStage>
  )
}
