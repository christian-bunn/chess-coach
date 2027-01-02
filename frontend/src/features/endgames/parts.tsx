import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { usePieces } from '../../board/pieces'
import { sans, type Side } from '../../board/game'
import { useMoveKeys } from '../../board/useMoveKeys'
import { boardColours, usePrefs } from '../../prefs'
import { fromNow } from '../../time'
import { Chip, Icon, type IconName } from '../../ui'
import { isTyping } from '../../ui/keys'
import type { Progress } from './api'

/** A small picture of a position. */
export function SmallBoard({ fen, side, marked = [] }: { fen: string; side: Side; marked?: string[] }) {
  const colours = boardColours(usePrefs().board)
  const drawn = usePieces()
  const squares = fen.split(' ')[0].split('/').flatMap((row, r) =>
    [...row].flatMap((c) => (/\d/.test(c) ? Array<string>(Number(c)).fill('') : [c]))
      .map((piece, f) => ({ piece, name: `${'abcdefgh'[f]}${8 - r}`, dark: (r + f) % 2 === 1 })))
  if (side === 'black') squares.reverse()
  return (
    <span className="endgames-small-board" aria-hidden>
      {squares.map(({ piece, name, dark }) => (
        <span key={name} className={marked.includes(name) ? 'marked' : ''} style={{ backgroundColor: dark ? colours.dark : colours.light }}>
          {piece && drawn[`${piece === piece.toUpperCase() ? 'w' : 'b'}${piece.toUpperCase()}`]()}
        </span>
      ))}
    </span>
  )
}

/** Where the student is with a drill or a pattern, in a word or two. Nothing for one that hasn't been tried. */
export function Standing({ progress }: { progress: Progress }) {
  if (progress.is_due) return <Chip tone="accent">Due<span className="endgames-wide"> for review</span></Chip>
  if (progress.mastered) return <Chip tone="good"><Icon name="star" size="1em" /> Mastered</Chip>
  if (progress.wins > 0) return <Chip tone="good"><Icon name="check" size="1em" /> Done</Chip>
  if (progress.attempts > 0) return <Chip>Started</Chip>
  return null
}

/** When it comes back, after a run. */
export function comesBack(progress: Progress): string {
  if (!progress.due) return ''
  const when = fromNow(progress.due)
  return progress.streak > 0 ? `It comes back ${when}, to check that it's stuck.` : `It comes back ${when}.`
}

export const countMoves = (n: number) => `${n} ${n === 1 ? 'move' : 'moves'}`

/** Enter and Space press the obvious button, unless the student is on another one. H asks for a hint. */
export function useKeys(go: (() => void) | null, hint: (() => void) | null = null) {
  const latest = useRef({ go, hint })
  latest.current = { go, hint }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return
      const { go, hint } = latest.current
      const does = e.key === 'Enter' || e.key === ' ' ? go : e.key.toLowerCase() === 'h' ? hint : null
      if (!does || (does === go && (e.target as HTMLElement).closest('button, a, summary'))) return
      // Taken before the board sees it, which would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      does()
    }
    // A button that was clicked lets go of the keyboard, so Enter is still for going on. `detail` counts the clicks of a
    // mouse or a finger; it's 0 when the button was pressed with a key.
    const clicked = (e: MouseEvent) => {
      const button = (e.target as HTMLElement).closest?.('button, summary')
      if (e.detail > 0 && button && button === document.activeElement && !button.closest('dialog')) (button as HTMLElement).blur()
    }
    window.addEventListener('keydown', pressed, true)
    window.addEventListener('click', clicked)
    return () => {
      window.removeEventListener('keydown', pressed, true)
      window.removeEventListener('click', clicked)
    }
  }, [])
}

/** Looking back over a run's moves, with the arrow keys or the buttons. `at` of its `total` moves are on the board;
 * `live` is the position being played from. A new move, or a new `phase` of the run, comes back to that one. */
export function useLook(total: number, phase: string) {
  const [look, setLook] = useState<number | null>(null)
  useEffect(() => setLook(null), [total, phase])
  const at = look === null ? total : Math.min(look, total)
  const step = (to: number) => setLook(to >= total ? null : Math.max(0, to))
  useMoveKeys(total === 0 ? null : {
    back: () => step(at - 1),
    forward: () => step(at + 1),
    first: () => step(0),
    last: () => step(total),
  })
  return { at, live: at === total, step }
}

/** The number that goes in front of the move at 0-based ply `i`, counted from `fen`; nothing for Black's, unless it
 * comes first. A drill's first move is move 1; `start` is for a position that is move 28 of a game. */
function moveNumber(fen: string, i: number, first: boolean, start = 1): string {
  const black = fen.split(' ')[1] === 'b' ? 1 : 0
  const n = Math.floor((i + black) / 2) + start
  return i % 2 === black ? `${n}.` : first ? `${n}…` : ''
}

/** "3… Kd6 4. e5" for moves in SAN that start at 0-based ply `from`. */
export const lineText = (fen: string, from: number, line: string[]) =>
  line.map((san, i) => `${moveNumber(fen, from + i, i === 0)} ${san}`.trim()).join(' ')

/** The moves so far, on one line that wraps. Choosing one shows the board after it. With `inGame` they're numbered
 * as the game they're from numbers them (the move number in `fen`), and not from 1. */
export function Line({ fen, moves, at, onStep, inGame = false }: {
  fen: string
  moves: string[]
  at: number
  onStep: (ply: number) => void
  inGame?: boolean
}) {
  const text = useMemo(() => sans(moves, fen), [moves, fen])
  const start = inGame ? Number(fen.split(' ')[5]) || 1 : 1
  const box = useRef<HTMLParagraphElement>(null)
  // The move on the board is kept in view, without scrolling anything else.
  useEffect(() => {
    const move = box.current?.querySelector<HTMLElement>('[aria-current]')
    if (!box.current || !move) return
    const top = move.offsetTop - box.current.offsetTop
    if (top < box.current.scrollTop || top + move.offsetHeight > box.current.scrollTop + box.current.clientHeight) {
      box.current.scrollTo({ top: top - box.current.clientHeight / 2 })
    }
  }, [at, moves.length])
  return (
    <p className="endgames-moves" ref={box} role="group" aria-label="Moves">
      {text.map((san, i) => {
        const number = moveNumber(fen, i, i === 0, start)
        return (
          <span key={i}>
            {number && <i>{number}</i>}
            <button type="button" aria-current={i + 1 === at || undefined} onClick={() => onStep(i + 1)} title="Show this position">{san}</button>
          </span>
        )
      })}
    </p>
  )
}

/** The end of a run: what was done, and what's next. */
export function Moment({ icon, title, children, actions }: {
  icon: IconName
  title: string
  children: ReactNode
  actions: ReactNode
}) {
  return (
    <div className="endgames-moment" role="status">
      <span className="endgames-moment-icon"><Icon name={icon} size={34} /></span>
      <h2>{title}</h2>
      <div className="endgames-moment-text">{children}</div>
      <div className="endgames-buttons">{actions}</div>
    </div>
  )
}

/** What a request brought, or why it didn't. `again` asks once more. */
export function useFetched<T>(fetch: () => Promise<T>) {
  const [state, setState] = useState<{ value: T | null; error: string | null }>({ value: null, error: null })
  const [asked, setAsked] = useState(0)
  useEffect(() => {
    let current = true
    fetch().then(
      (value) => current && setState({ value, error: null }),
      (e: Error) => current && setState({ value: null, error: e.message }),
    )
    return () => {
      current = false
    }
  }, [asked])
  const again = () => {
    setState({ value: null, error: null })
    setAsked((n) => n + 1)
  }
  return { ...state, again }
}

const storage = (key: string) => `chess-coach.endgames.${key}`

/** A run half way through is still there after a reload. */
export function recall<T>(key: string): T | null {
  try {
    return JSON.parse(sessionStorage.getItem(storage(key)) ?? 'null') as T | null
  } catch {
    return null
  }
}

export function remember(key: string, value: unknown) {
  try {
    if (value === null) sessionStorage.removeItem(storage(key))
    else sessionStorage.setItem(storage(key), JSON.stringify(value))
  } catch {
    // Then a reload starts it over; nothing recorded is lost.
  }
}
