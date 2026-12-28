import { useMemo } from 'react'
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

/** Text with the moves it mentions as links: pointing at one shows it on the board. */
export function MoveRefText({ text, context, fen, onPreview, line = false }: MoveRefTextProps) {
  const segments = useMemo(() => (context ? findMoveRefs(text, context, fen) : [text]), [text, context, fen])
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
            title={segment.label}
            onMouseEnter={() => onPreview(segment)}
            onMouseLeave={() => onPreview(null)}
            onFocus={() => onPreview(segment)}
            onBlur={() => onPreview(null)}
            onClick={() => onPreview(segment)}
          >
            {line ? inLine(segments, i) : segment.text}
          </button>
        ),
      )}
    </>
  )
}
