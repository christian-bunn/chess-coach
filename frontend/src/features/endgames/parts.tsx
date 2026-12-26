import { useEffect, useRef, useState, type ReactNode } from 'react'
import { defaultPieces } from 'react-chessboard'
import type { Side } from '../../board/game'
import { boardColours, usePrefs } from '../../prefs'
import { fromNow } from '../../time'
import { Chip, Icon, type IconName } from '../../ui'
import { isTyping } from '../../ui/keys'
import type { Progress } from './api'

/** A small picture of a position. */
export function SmallBoard({ fen, side, marked = [] }: { fen: string; side: Side; marked?: string[] }) {
  const colours = boardColours(usePrefs().board)
  const squares = fen.split(' ')[0].split('/').flatMap((row, r) =>
    [...row].flatMap((c) => (/\d/.test(c) ? Array<string>(Number(c)).fill('') : [c]))
      .map((piece, f) => ({ piece, name: `${'abcdefgh'[f]}${8 - r}`, dark: (r + f) % 2 === 1 })))
  if (side === 'black') squares.reverse()
  return (
    <span className="endgames-small-board" aria-hidden>
      {squares.map(({ piece, name, dark }) => (
        <span key={name} className={marked.includes(name) ? 'marked' : ''} style={{ backgroundColor: dark ? colours.dark : colours.light }}>
          {piece && defaultPieces[`${piece === piece.toUpperCase() ? 'w' : 'b'}${piece.toUpperCase()}`]()}
        </span>
      ))}
    </span>
  )
}

/** Where the student is with a drill or a pattern, in a word or two. Nothing for one that hasn't been tried. */
export function Standing({ progress }: { progress: Progress }) {
  if (progress.is_due) return <Chip tone="accent">Due for review</Chip>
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

/** Enter and Space press the obvious button, unless the student is on another one. H asks for a hint. */
export function useKeys(go: (() => void) | null, hint: (() => void) | null = null) {
  const latest = useRef({ go, hint })
  latest.current = { go, hint }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return
      const { go, hint } = latest.current
      const does = e.key === 'Enter' || e.key === ' ' ? go : e.key === 'h' ? hint : null
      if (!does || (does === go && (e.target as HTMLElement).closest('button, a, summary'))) return
      // Taken before the board sees it, which would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      does()
    }
    window.addEventListener('keydown', pressed, true)
    return () => window.removeEventListener('keydown', pressed, true)
  }, [])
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
