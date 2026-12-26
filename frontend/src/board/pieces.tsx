import type { CSSProperties, ReactNode } from 'react'
import { defaultPieces, type PieceRenderObject } from 'react-chessboard'
import { usePrefs, type PieceSet } from '../prefs'

// The piece sets. Classic is the board library's own. Modern and Letters are drawn here, on the same 45-unit grid,
// so any of them drops into the board, the small boards in lists, the rows of taken pieces and the promotion choice.

export type { PieceSet }
export const PIECE_SETS: { id: PieceSet; name: string }[] = [
  { id: 'classic', name: 'Classic' },
  { id: 'modern', name: 'Modern' },
  { id: 'letters', name: 'Letters' },
]

type Colour = 'w' | 'b'
type Kind = 'P' | 'N' | 'B' | 'R' | 'Q' | 'K'
interface Ink { body: string; edge: string; mark: string }
// Light pieces with a dark edge, dark pieces with light detail: both read on every board colour.
const INK: Record<Colour, Ink> = {
  w: { body: '#f7f2e9', edge: '#342d3a', mark: '#342d3a' },
  b: { body: '#322c39', edge: '#131016', mark: '#eee6da' },
}

// --- Modern: flat shapes, one weight of line -------------------------------------------------------------------

/** What every piece stands on. */
const BASE = 'M11.500 38.500h22a1.500 1.500 0 0 0 1.500-1.500v-.5a2.500 2.500 0 0 0-2.500-2.500h-20a2.500 2.500 0 0 0-2.500 2.500v.5a1.500 1.500 0 0 0 1.500 1.500z'
const BAND = <rect x="12" y="30" width="21" height="4" rx="1.700" />

const MODERN: Record<Kind, (ink: Ink) => ReactNode> = {
  P: () => (
    <>
      <path d="M16.500 34c.6-4.300 2.800-7 3.300-10.500h5.400c.5 3.500 2.700 6.200 3.300 10.500z" />
      <rect x="16" y="21" width="13" height="3.200" rx="1.600" />
      <circle cx="22.500" cy="15" r="5.800" />
    </>
  ),
  R: () => (
    <>
      <path d="M15 34l1.600-14.500h11.800L30 34z" />
      <path d="M12.500 20v-9.500h4.300v3h3.600v-3h4.200v3h3.600v-3h4.300V20z" />
    </>
  ),
  N: (ink) => (
    <>
      <path d="M14 34c.2-4.300 1.500-7.300 4.200-9.800l-2.700.8-2.400 1.600c-1 .7-2.400.4-3.100-.6l-.9-1.400c-.5-.8-.4-1.800.2-2.500l6-7.400 1.100-5c.2-1 1.400-1.300 2.100-.6l2.700 2.800c6.200 1 10.300 6.300 10.300 14.100V34z" />
      <circle cx="15.800" cy="18" r="1.150" fill={ink.mark} stroke="none" />
      <path d="M24.500 15.500c2.600 2.300 3.800 5.600 3.800 10" fill="none" stroke={ink.mark} strokeWidth="1.100" opacity="0.55" />
    </>
  ),
  B: (ink) => (
    <>
      <path d="M17 34c.5-2.800 2.300-4.500 2.800-7h5.400c.5 2.500 2.300 4.200 2.800 7z" />
      <rect x="16" y="24.500" width="13" height="3.200" rx="1.600" />
      <path d="M22.500 8.300c-4.300 3.700-6.500 7.300-6.500 10.900 0 3.500 2.800 5.600 6.500 5.600s6.500-2.100 6.500-5.600c0-3.600-2.200-7.200-6.500-10.900z" />
      <path d="M25 12.800l-3.600 5.400" fill="none" stroke={ink.mark} strokeWidth="1.500" />
      <circle cx="22.500" cy="6.200" r="2.100" />
    </>
  ),
  Q: () => (
    <>
      <path d="M11.500 30.500 9.600 16.200l5.200 6.300 1.700-9.300 4.100 8.800 1.900-9.800 1.900 9.800 4.100-8.800 1.700 9.300 5.200-6.300-1.900 14.300z" />
      {BAND}
      {[[9.600, 14.200], [16.500, 11.200], [22.500, 10.200], [28.500, 11.200], [35.400, 14.200]].map(([cx, cy]) => (
        <circle key={cx} cx={cx} cy={cy} r="2.150" />
      ))}
    </>
  ),
  K: (ink) => (
    <>
      <path d="M12.800 30.500c-.6-4.300-3.300-6.800-3.300-10.300 0-3.600 2.900-5.700 6.200-5.700 2.800 0 5.200 1.500 6.800 4 1.600-2.500 4-4 6.800-4 3.300 0 6.200 2.100 6.200 5.700 0 3.500-2.700 6-3.300 10.300z" />
      <path d="M22.500 18.500v11.500" fill="none" stroke={ink.mark} strokeWidth="1.100" opacity="0.55" />
      {BAND}
      <path d="M21.200 4.500h2.600v2.900h2.900V10h-2.900v4h-2.600v-4h-2.900V7.400h2.900z" />
    </>
  ),
}

function modern(colour: Colour, kind: Kind) {
  const ink = INK[colour]
  return (props?: { svgStyle?: CSSProperties }) => (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="100%" height="100%" style={props?.svgStyle}>
      {/* Drawn a little small, then grown from the foot, so the base sits near the bottom of the square. */}
      <g
        fill={ink.body} stroke={ink.edge} strokeWidth="1.300" strokeLinejoin="round" strokeLinecap="round"
        transform="translate(22.500 40.200) scale(1.130) translate(-22.500 -39)"
      >
        {MODERN[kind](ink)}
        <path d={BASE} />
      </g>
    </svg>
  )
}

// --- Letters: the piece's letter on a counter, for reading a position at a glance -----------------------------

function letter(colour: Colour, kind: Kind) {
  const ink = INK[colour]
  return (props?: { svgStyle?: CSSProperties }) => (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="100%" height="100%" style={props?.svgStyle}>
      <circle cx="22.500" cy="22.500" r="16.500" fill={ink.body} stroke={ink.edge} strokeWidth="1.600" />
      <circle cx="22.500" cy="22.500" r="13.600" fill="none" stroke={ink.mark} strokeWidth="0.700" opacity="0.35" />
      <text
        x="22.500" y="22.500" dy="0.360em" textAnchor="middle" fill={ink.mark}
        style={{ font: '760 20px "Bricolage Grotesque Variable", system-ui, sans-serif' }}
      >
        {kind}
      </text>
    </svg>
  )
}

const made = (make: (colour: Colour, kind: Kind) => PieceRenderObject[string]): PieceRenderObject =>
  Object.fromEntries((['w', 'b'] as const).flatMap((c) => (['P', 'N', 'B', 'R', 'Q', 'K'] as const).map((k) => [`${c}${k}`, make(c, k)])))

const SETS: Record<PieceSet, PieceRenderObject> = { classic: defaultPieces, modern: made(modern), letters: made(letter) }

/** The pieces of a set, by code: "wK", "bN". */
export const piecesOf = (set: PieceSet): PieceRenderObject => SETS[set] ?? defaultPieces

/** The pieces in the set the student has chosen. */
export function usePieces(): PieceRenderObject {
  return piecesOf(usePrefs().pieces)
}
