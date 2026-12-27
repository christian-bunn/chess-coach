import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Button, Icon, Tabs } from '../../ui'
import type { TacticsPuzzle } from './api'
import { halfTyped } from '../lessons/typed'
import { written } from './entered'
import type { Entry, Solver } from './usePuzzle'

/** The switch for entering the whole line before anything moves. */
export function CalculateSwitch({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  return (
    <div className="tactics-calculate">
      <div>
        <strong>Calculate first</strong>
        <span className="muted">Enter the whole line before a piece moves.</span>
      </div>
      <button type="button" role="switch" aria-checked={on} aria-label="Calculate first" className="switch" onClick={() => onChange(!on)}><span /></button>
    </div>
  )
}

const PROMOTIONS = [
  { id: 'q', label: 'Queen' }, { id: 'r', label: 'Rook' }, { id: 'b', label: 'Bishop' }, { id: 'n', label: 'Knight' },
]

/** The line so far, and what can be done with it. `typed`: the square being typed, as it stands. */
export function EntryPanel({ puzzle, entry, typed }: { puzzle: TacticsPuzzle; entry: Entry; typed: string }) {
  const { line, from, refusal, promote } = entry
  const mine = line.length % 2 === 0
  const half = halfTyped(typed) !== null
  return (
    <div className="tactics-entry">
      {line.length > 0 ? (
        <EnteredLine puzzle={puzzle} line={line} />
      ) : (
        <p>Work out the whole line in your head: your move, the reply you expect, your next move, and on to the end.</p>
      )}
      {refusal && <p className="tactics-refusal"><Icon name="info" /> {refusal}</p>}
      {promote && (
        <Tabs label="What the pawn becomes" options={PROMOTIONS} value={line.at(-1)![4]} onChange={promote} />
      )}
      <p className="muted tactics-typed">
        <span>
          {from ? `From ${from} to where?` : mine ? 'Your move: tap or type where from, then where to.' : 'The reply you expect: where from, then where to.'}
        </span>
        <kbd className={half ? 'half' : ''}>{typed}</kbd>
      </p>
      <div className="tactics-buttons">
        <Button variant="primary" title="Check my line (Enter)" onClick={entry.check} disabled={!line.length}>Check my line</Button>
        <Button title="Take back the last move (Backspace)" onClick={entry.undo} disabled={!line.length && !from}>Take back</Button>
        <Button onClick={entry.clear} disabled={!line.length}>Clear</Button>
      </div>
    </div>
  )
}

/** The moves that were entered. Once they're being played out, `seen` of them have been right, and with `wrong` the
 * one after those wasn't. */
export function EnteredLine({ puzzle, line, seen, wrong = false }: { puzzle: TacticsPuzzle; line: string[]; seen?: number; wrong?: boolean }) {
  return (
    <ol className="tactics-entered" aria-label="The line you entered">
      {written(puzzle, line).map(({ san, number, mine }, i) => {
        const how = seen === undefined ? '' : i < seen ? 'good' : i === seen && wrong ? 'bad' : ''
        return (
          <li key={i} className={`${mine ? 'mine' : 'reply'} ${how}`}>
            <span className="which" aria-hidden>{i + 1}</span>
            {number}{san}
            {how && <Icon name={how === 'good' ? 'check' : 'cross'} />}
            {how && <span className="tactics-unseen">{how === 'good' ? 'right' : 'wrong'}</span>}
          </li>
        )
      })}
    </ol>
  )
}

/** What was seen beforehand, once it's over. Nothing if no line was entered, or none of it was right. */
export function Foreseen({ solver }: { solver: Solver }) {
  const { foreseen, slipped, retried } = solver
  // With a single move to find there was no line to see ahead, so there's nothing to say about it.
  if (!foreseen?.seen || foreseen.of < 2) return null
  const again = slipped || retried ? 'This time you' : 'You'
  return (
    <p className="tactics-foreseen">
      <Icon name="eye" />
      {foreseen.full
        ? `${again} saw the whole line before a piece moved.`
        : `${again} saw ${foreseen.seen} of its ${foreseen.of} moves in advance, counting the replies.`}
    </p>
  )
}

/** The numbers on the arrows of a line that's being entered, each in the corner of the square its move goes to. The
 * board draws the arrows but has no numbers for them, so these are laid over it, from the row under the board. */
export function MoveNumbers({ line }: { line: string[] }) {
  const here = useRef<HTMLSpanElement>(null)
  const [board, setBoard] = useState<HTMLElement | null>(null)
  const [facing, setFacing] = useState<'white' | 'black'>('white')
  useEffect(() => {
    const found = here.current?.closest('.board-column')?.querySelector<HTMLElement>('.board')
    if (!found) return
    // Which way round it is can only be read off the board: it has been flipped when h1 comes first.
    const look = () => setFacing(found.querySelector('[data-square]')?.getAttribute('data-square') === 'h1' ? 'black' : 'white')
    look()
    setBoard(found)
    const watching = new MutationObserver(look)
    watching.observe(found, { childList: true, subtree: true })
    return () => watching.disconnect()
  }, [])
  const squares = new Map<string, number[]>()
  line.forEach((uci, i) => squares.set(uci.slice(2, 4), [...(squares.get(uci.slice(2, 4)) ?? []), i]))
  return (
    <>
      <span ref={here} hidden />
      {board && createPortal(
        [...squares].map(([square, moves]) => {
          const file = square.charCodeAt(0) - 97
          const rank = Number(square[1]) - 1
          const [x, y] = facing === 'white' ? [file, 7 - rank] : [7 - file, rank]
          return (
            <span key={square} className="tactics-numbers" style={{ left: `${x * 12.5}%`, top: `${y * 12.5}%` }} aria-hidden>
              {moves.map((i) => <b key={i} className={i % 2 === 0 ? 'mine' : 'reply'}>{i + 1}</b>)}
            </span>
          )
        }),
        board,
      )}
    </>
  )
}
