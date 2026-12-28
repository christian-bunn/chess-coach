import type { ReactNode } from 'react'
import type { Classification, Eval } from '../api'

/**
 * A thumb, drawn rather than typed: the emoji is multicoloured, and these badges are a white mark on a
 * coloured disc. It takes its colour from the badge and its size from the font, like the characters do.
 */
function ThumbsUp() {
  return (
    <svg viewBox="0 0 24 24" width="1.3em" height="1.3em" fill="currentColor" aria-hidden style={{ display: 'block' }}>
      {/* The wrist, held apart from the hand by the gap between them. */}
      <rect x="2" y="11" width="5" height="10.5" rx="1.2" />
      {/* The folded fingers. */}
      <rect x="8.6" y="11" width="12.8" height="10.5" rx="2.6" />
      {/* The thumb, a capsule leaning out of the top of the hand. */}
      <path d="M12.8 10.2 11.9 5" stroke="currentColor" strokeWidth="5.4" strokeLinecap="round" fill="none" />
    </svg>
  )
}

/** An open book, in the badge's own white like the other marks. */
function OpenBook() {
  return (
    <svg viewBox="0 0 24 24" width="1.35em" height="1.35em" fill="currentColor" aria-hidden style={{ display: 'block' }}>
      <path d="M11 6.200C9 4.800 6.400 4.300 3 4.500v13c3.400-.2 6 .3 8 1.700zM13 6.200c2-1.400 4.600-1.900 8-1.700v13c-3.400-.2-6 .3-8 1.700z" />
    </svg>
  )
}

export const GRADE_META: Record<Classification, { label: string; symbol: ReactNode; color: string }> = {
  great: { label: 'Great move', symbol: '!', color: '#5c9ce0' },
  best: { label: 'Best move', symbol: '★', color: '#3fa874' },
  excellent: { label: 'Excellent', symbol: <ThumbsUp />, color: '#5fb283' },
  good: { label: 'Good', symbol: '✓', color: '#7d9c86' },
  book: { label: 'Book', symbol: <OpenBook />, color: '#b08a5b' },
  forced: { label: 'Forced', symbol: '□', color: '#8f8796' },
  inaccuracy: { label: 'Inaccuracy', symbol: '?!', color: '#d9a72e' },
  mistake: { label: 'Mistake', symbol: '?', color: '#e0823d' },
  miss: { label: 'Missed win', symbol: '✗', color: '#dc6452' },
  blunder: { label: 'Blunder', symbol: '??', color: '#c63f45' },
}

/** A grade's colour for the squares its move left and landed on: see-through, so the board's own colours show. */
export const gradeTint = (grade: Classification): string => `${GRADE_META[grade].color}a6`

export const GOOD_GRADES: ReadonlySet<Classification> = new Set(['great', 'best', 'excellent', 'good', 'book'])

/** "+1.3", "-0.4", "M3", "-M2", or "1-0" / "0-1" once the game is over. */
export function formatEval(ev: Eval): string {
  if (ev.mate === 0) return ev.white_win >= 50 ? '1-0' : '0-1'
  if (ev.mate !== null) return `${ev.mate > 0 ? '' : '-'}M${Math.abs(ev.mate)}`
  const pawns = (ev.cp ?? 0) / 100
  return `${pawns > 0 ? '+' : ''}${pawns.toFixed(1)}`
}
