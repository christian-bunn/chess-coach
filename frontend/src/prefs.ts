import { useSyncExternalStore } from 'react'

/** How the app looks, kept in this browser. (What the coach does in a game is kept with the game: useCoachGame.) */
export interface Prefs {
  theme: 'system' | 'dark' | 'light'
  board: BoardTheme
  coordinates: boolean
  /** Dots on the squares a chosen piece can go to. */
  legalMoves: boolean
  /** How fast a piece glides to its square. */
  speed: Speed
  /** A pawn reaching the last rank becomes a queen without asking. */
  autoQueen: boolean
  /** After a puzzle solved cleanly, go on to the next one without waiting to be asked. */
  autoNext: boolean
  /** The evaluation bar beside the board in a game where the coach shows it. */
  evalBar: boolean
  /** Which drawing of the pieces (board/pieces.tsx). */
  pieces: PieceSet
  /** In a game: a move made while the opponent is thinking is played the moment it's your turn. */
  premoves: boolean
}

export type PieceSet = 'classic' | 'modern' | 'letters'

export type Speed = 'off' | 'fast' | 'normal' | 'slow'
/** The glide in milliseconds; 0 is no glide at all. */
export const GLIDE: Record<Speed, number> = { off: 0, fast: 110, normal: 180, slow: 320 }

export type BoardTheme = 'rosewood' | 'slate' | 'maple' | 'dusk'
export const BOARD_THEMES: { id: BoardTheme; name: string; light: string; dark: string }[] = [
  { id: 'rosewood', name: 'Rosewood', light: '#ecdac4', dark: '#a2614f' },
  { id: 'maple', name: 'Maple', light: '#f2e2c4', dark: '#bf8f58' },
  { id: 'slate', name: 'Slate', light: '#dde3ec', dark: '#6f83a3' },
  { id: 'dusk', name: 'Dusk', light: '#dcd3e6', dark: '#7d6a99' },
]

const KEY = 'chess-coach.prefs'
const DEFAULTS: Prefs = { theme: 'dark', board: 'rosewood', coordinates: true, legalMoves: true, speed: 'normal', autoQueen: false, autoNext: false, evalBar: true, pieces: 'classic', premoves: true }

function load(): Prefs {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<Prefs>
    const prefs = { ...DEFAULTS, ...saved }
    if (!(prefs.speed in GLIDE)) prefs.speed = DEFAULTS.speed
    if (!['classic', 'modern', 'letters'].includes(prefs.pieces)) prefs.pieces = DEFAULTS.pieces
    return BOARD_THEMES.some((t) => t.id === prefs.board) ? prefs : { ...prefs, board: DEFAULTS.board }
  } catch {
    return DEFAULTS
  }
}

let prefs = load()
const listeners = new Set<() => void>()
const systemLight = window.matchMedia('(prefers-color-scheme: light)')

/** Put the theme on the page, where the stylesheets read it. */
function apply() {
  const light = prefs.theme === 'light' || (prefs.theme === 'system' && systemLight.matches)
  document.documentElement.dataset.theme = light ? 'light' : 'dark'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', light ? '#efecf3' : '#17131b')
}
systemLight.addEventListener('change', apply)
apply()

export function setPrefs(change: Partial<Prefs>) {
  prefs = { ...prefs, ...change }
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs))
  } catch {
    // not remembered; fine
  }
  apply()
  listeners.forEach((l) => l())
}

export function usePrefs(): Prefs {
  return useSyncExternalStore(
    (changed) => {
      listeners.add(changed)
      return () => listeners.delete(changed)
    },
    () => prefs,
  )
}

export const boardColours = (theme: BoardTheme) => BOARD_THEMES.find((t) => t.id === theme) ?? BOARD_THEMES[0]
