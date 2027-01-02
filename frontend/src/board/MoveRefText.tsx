import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { findMoveRefs, type MoveRef, type Segment } from './moveRefs'

interface MoveRefTextProps {
  text: string
  /** The game (UCI moves) as it stood when the text was written; without it, the text stays plain. */
  context?: string[]
  /** Where that game began, if it was from a position that was set up. */
  fen?: string | null
  /** Show a move on the board (null: back to what it showed before). */
  onPreview: (move: MoveRef | null) => void
  /** The text is one line of moves ("12.Nf3 12...Nc6 13.d4"), to be read as it's usually written ("12.Nf3 Nc6 13.d4"). */
  line?: boolean
}

/** Black's reply without its number, where it follows White's move directly. */
function inLine(segments: Segment[], i: number): string {
  const { text } = segments[i] as MoveRef
  const follows = i >= 2 && typeof segments[i - 2] !== 'string' && /^\s+$/.test(String(segments[i - 1]))
  return follows ? text.replace(/^\d+\.\.\.\s?/, '') : text
}

/**
 * Text with the moves it mentions as links: pointing at one shows it on the board, and pointing away puts the board
 * back. A finger can't point, so a tap shows the move, and the next tap anywhere puts the board back: on the move
 * again, or on the board to get on with it (that tap still does what it would have done).
 */
export function MoveRefText({ text, context, fen, onPreview, line = false }: MoveRefTextProps) {
  const segments = useMemo(() => (context ? findMoveRefs(text, context, fen) : [text]), [text, context, fen])
  // The move a tap is showing, if one is.
  const [tapped, setTapped] = useState<number | null>(null)
  // Whether the press now under way is a finger's (or a pen's) and not a mouse's.
  const finger = useRef(false)
  const mine = useId()
  const preview = useRef(onPreview)
  preview.current = onPreview
  useEffect(() => {
    if (tapped === null) return
    const away = (event: PointerEvent) => {
      const on = event.target instanceof Element ? event.target.closest('.move-ref') : null
      // One of these moves: its own tap decides. Another text's: that one shows its move, and this one is done.
      if (on?.getAttribute('data-of') === mine) return
      setTapped(null)
      if (!on) preview.current(null)
    }
    // Before anything else hears of the tap, so that the board is back by the time the tap reaches it.
    document.addEventListener('pointerdown', away, true)
    return () => document.removeEventListener('pointerdown', away, true)
  }, [tapped, mine])
  // The text has changed under a move that was showing: it's not this text's to take away any more.
  useEffect(() => setTapped(null), [text])
  return (
    <>
      {segments.map((segment, i) =>
        typeof segment === 'string' ? (
          segment
        ) : (
          <button
            key={i}
            type="button"
            className="move-ref"
            data-of={mine}
            title={segment.label}
            onMouseEnter={() => onPreview(segment)}
            onMouseLeave={() => tapped === null && onPreview(null)}
            onFocus={() => onPreview(segment)}
            onBlur={() => tapped === null && onPreview(null)}
            onPointerDown={(event) => {
              finger.current = event.pointerType !== 'mouse'
            }}
            onClick={() => {
              if (!finger.current) return onPreview(segment)
              // A second tap on the move that's showing puts the board back.
              const again = tapped === i
              setTapped(again ? null : i)
              onPreview(again ? null : segment)
            }}
          >
            {line ? inLine(segments, i) : segment.text}
          </button>
        ),
      )}
    </>
  )
}
