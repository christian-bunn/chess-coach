import type { Chess, Square } from 'chess.js'
import { useEffect, useId, useRef, useState, type CSSProperties } from 'react'
import { Chessboard, defaultArrowOptions, type Arrow } from 'react-chessboard'
import type { Classification } from '../api'
import { GRADE_META } from './grades'
import { GLIDE, boardColours, usePrefs } from '../prefs'
import { usePieces } from './pieces'
import { playMove } from './sounds'

/** A square picked out: a right or wrong answer, something to look at, or one the student has chosen. */
export type Mark = 'good' | 'bad' | 'info' | 'chosen'

export interface BoardProps {
  game: Chess
  orientation: 'white' | 'black'
  /** True when the user may move (their turn, nothing pending). */
  interactive: boolean
  /** Whose pieces the user moves; 'both' for a board that's just for trying things. */
  userColor: 'w' | 'b' | 'both'
  lastMove: { from: string; to: string } | null
  /** The colour of that move's two squares, where it says something about the move (its grade, in a review). */
  moveColour?: string | null
  badge: { square: string; classification: Classification } | null
  arrows: Arrow[]
  onMove: (uci: string) => void
  /** Shown over the top of the board, for a drill that hides the pieces. Not for a move: it would cover them. */
  caption?: string
  /** Animate pieces to their new squares (off for instant previews). */
  animate?: boolean
  /** A square to draw attention to, e.g. the piece a hint points at. */
  highlight?: string | null
  /** Squares picked out in colour. */
  marks?: Record<string, Mark>
  /** Small numbers on the corners of squares: which answer a move drawn to that square belongs to. */
  labels?: Record<string, { text: string; colour: string }[]>
  /** Tapping a square answers a question instead of moving a piece. */
  onSquare?: (square: string) => void
  /** Told each square the student touches (a click, or picking a piece up), without changing what the touch does. */
  onTouch?: (square: string) => void
  /** Off for drills where reading the squares is the point. */
  coordinates?: boolean
  /** In a game, while it isn't the student's turn: a move they make with their own pieces is handed over here, to be
   * played when it is (null: they've called it off). Any square can be named; whether the move is legal is settled
   * then, since the position will have changed. */
  onPremove?: (uci: string | null) => void
  /** The move that's waiting, to show on the board. */
  premove?: { from: string; to: string } | null
}

const LAST_MOVE = 'rgba(240, 186, 62, 0.5)'
const SELECTED = 'rgba(74, 134, 214, 0.55)'
const PREMOVE = 'rgba(92, 104, 150, 0.7)'
const MARKS: Record<Mark, string> = {
  good: 'rgba(66, 168, 112, 0.72)',
  bad: 'rgba(214, 69, 64, 0.72)',
  info: 'rgba(74, 134, 214, 0.6)',
  chosen: 'rgba(240, 186, 62, 0.72)',
}
const MOVE_DOT = 'radial-gradient(circle, rgba(0, 0, 0, 0.18) 21%, transparent 23%)'
const CAPTURE_RING = 'radial-gradient(circle, transparent 57%, rgba(0, 0, 0, 0.18) 59%)'
/** What the student draws for themselves with the right mouse button: plain, and with Shift, Alt or Ctrl held. */
const DRAWN = {
  default: 'rgba(38, 140, 62, 0.82)',
  shift: 'rgba(204, 58, 52, 0.82)',
  alt: 'rgba(42, 118, 208, 0.82)',
  ctrl: 'rgba(226, 164, 28, 0.86)',
}
const ARROW_OPTIONS = { ...defaultArrowOptions, colors: { ...defaultArrowOptions.colors, ...DRAWN, meta: DRAWN.ctrl } }
const CHECK = 'radial-gradient(circle, rgba(255, 0, 0, 0.85) 0%, rgba(231, 0, 0, 0.5) 30%, transparent 75%)'

export function Board({
  game,
  orientation,
  interactive,
  userColor,
  lastMove,
  moveColour = null,
  badge,
  arrows,
  onMove,
  caption,
  animate = true,
  highlight = null,
  marks,
  labels,
  onSquare,
  onTouch,
  coordinates,
  onPremove,
  premove = null,
}: BoardProps) {
  const prefs = usePrefs()
  const pieces = usePieces()
  const colours = boardColours(prefs.board)
  const id = useId()
  const [selected, setSelected] = useState<Square | null>(null)
  const [promotion, setPromotion] = useState<{ from: Square; to: Square } | null>(null)
  // Circles the student has put on squares with the right mouse button. Like their arrows, they go when the position
  // changes or the board is clicked.
  const [rings, setRings] = useState<Record<string, string>>({})
  const held = useRef<keyof typeof DRAWN>('default')
  const noRings = () => setRings((now) => (Object.keys(now).length ? {} : now))
  const fen = game.fen()
  const glide = GLIDE[prefs.speed]

  useEffect(() => {
    setSelected(null)
    setPromotion(null)
  }, [fen, interactive])
  useEffect(noRings, [fen])

  // A move makes its sound here, the one place every mode's board comes through. Previews and stepping back
  // through a game arrive with the animation off and stay silent. `sounded` is what holds a move that lands
  // while a preview is still up (animation off for that render, on for the next) to a single sound.
  const shown = useRef<{ before: string | null; fen: string | null; sounded: boolean }>({
    before: null,
    fen: null,
    sounded: false,
  })
  useEffect(() => {
    const state = shown.current
    if (state.fen !== fen) {
      state.before = state.fen
      state.fen = fen
      state.sounded = false
    }
    if (state.sounded || !state.before || !lastMove || !animate) return
    state.sounded = true
    playMove(state.before, game, lastMove.from, lastMove.to)
  }, [fen, animate])

  const legalFrom = (square: Square) => game.moves({ square, verbose: true })

  /** Make the move if legal; pawn moves to the last rank open the promotion picker first. */
  const tryMove = (from: Square, to: Square): 'moved' | 'promotion' | 'illegal' => {
    const candidates = legalFrom(from).filter((m) => m.to === to)
    if (candidates.length === 0) return 'illegal'
    if (candidates.some((m) => m.promotion)) {
      if (prefs.autoQueen) {
        onMove(`${from}${to}q`)
        return 'moved'
      }
      setPromotion({ from, to })
      return 'promotion'
    }
    onMove(from + to)
    return 'moved'
  }

  const mover = userColor === 'both' ? game.turn() : userColor
  // Asked of the game, not of the drawn board: while a piece glides, the library still has the position before the
  // move, and a quick player's next click would land on that.
  const ownsPiece = (square: string | null | undefined) =>
    interactive && !onSquare && !!square && game.get(square as Square)?.color === mover
  // Waiting for the opponent, in a game that takes moves ahead of time.
  const ahead = !interactive && !onSquare && !!onPremove && userColor !== 'both'
  const waitingPiece = (square: string | null | undefined) => ahead && !!square && game.get(square as Square)?.color === userColor

  const squareStyles: Record<string, CSSProperties> = {}
  const style = (square: string, extra: CSSProperties) => {
    squareStyles[square] = { ...squareStyles[square], ...extra }
  }
  if (lastMove) {
    style(lastMove.from, { backgroundColor: moveColour ?? LAST_MOVE })
    style(lastMove.to, { backgroundColor: moveColour ?? LAST_MOVE })
  }
  for (const [square, mark] of Object.entries(marks ?? {})) style(square, { backgroundColor: MARKS[mark] })
  if (highlight) style(highlight, { boxShadow: 'inset 0 0 0 5px #f0c03a', backgroundColor: 'rgba(240, 192, 58, 0.45)' })
  if (game.inCheck()) {
    const king = game.findPiece({ type: 'k', color: game.turn() })[0]
    if (king) style(king, { backgroundImage: CHECK })
  }
  // The badge hangs over its square's top-right corner, except where the board's edge would cut it off.
  const badgeClass = (square: string) => {
    const [file, rank] = [square[0], square[1]]
    const top = rank === (orientation === 'white' ? '8' : '1')
    const right = file === (orientation === 'white' ? 'h' : 'a')
    return `square-badge${top ? ' edge-top' : ''}${right ? ' edge-right' : ''}`
  }
  /** Where a square is on the board as it's turned: its column and row, from the top left. */
  const place = (square: string) => {
    const [file, rank] = [square.charCodeAt(0) - 97, Number(square[1]) - 1]
    return orientation === 'white' ? { column: file, row: 7 - rank } : { column: 7 - file, row: rank }
  }
  if (premove) {
    style(premove.from, { backgroundColor: PREMOVE })
    style(premove.to, { backgroundColor: PREMOVE })
  }
  if (selected) {
    style(selected, { backgroundColor: SELECTED })
    for (const move of prefs.legalMoves && !ahead ? legalFrom(selected) : []) {
      style(move.to, { backgroundImage: move.isCapture() ? CAPTURE_RING : MOVE_DOT })
    }
  }

  return (
    <div className="board">
      <Chessboard
        options={{
          id,
          position: fen,
          boardOrientation: orientation,
          showAnimations: animate && glide > 0,
          animationDurationInMs: glide,
          arrowOptions: ARROW_OPTIONS,
          pieces,
          allowDragging: (interactive || ahead) && !onSquare,
          showNotation: coordinates ?? prefs.coordinates,
          arrows,
          darkSquareStyle: { backgroundColor: colours.dark },
          // Coordinates scale with the board instead of staying at a fixed tiny size.
          alphaNotationStyle: { fontSize: 'calc(var(--board-size) / 8 * 0.17)', fontWeight: 600 },
          numericNotationStyle: { fontSize: 'calc(var(--board-size) / 8 * 0.17)', fontWeight: 600 },
          lightSquareStyle: { backgroundColor: colours.light },
          canDragPiece: ({ square }) => ownsPiece(square) || waitingPiece(square),
          onPieceDrag: ({ square }) => {
            setSelected(square as Square | null)
            if (square) onTouch?.(square)
          },
          onPieceDrop: ({ sourceSquare, targetSquare }) => {
            setSelected(null)
            if (ahead && targetSquare) {
              // It stays where it is for now: the squares are marked, and it's played when the turn comes.
              if (targetSquare !== sourceSquare && waitingPiece(sourceSquare)) onPremove?.(`${sourceSquare}${targetSquare}`)
              return false
            }
            if (!interactive || !targetSquare) return false
            return tryMove(sourceSquare as Square, targetSquare as Square) === 'moved'
          },
          onSquareMouseDown: (_, e) => {
            if (e.button === 2) held.current = e.shiftKey ? 'shift' : e.altKey ? 'alt' : e.ctrlKey || e.metaKey ? 'ctrl' : 'default'
          },
          onSquareRightClick: ({ square }) => {
            setSelected(null)
            // The right button calls off a move that's waiting, as it does on the big chess sites.
            if (premove) return onPremove?.(null)
            const colour = DRAWN[held.current]
            setRings(({ [square]: had, ...rest }) => (had === colour ? rest : { ...rest, [square]: colour }))
          },
          onSquareClick: ({ square }) => {
            noRings()
            onTouch?.(square)
            if (onSquare) {
              onSquare(square)
              return
            }
            if (ahead) {
              if (selected && square !== selected) {
                onPremove?.(`${selected}${square}`)
                setSelected(null)
              } else if (waitingPiece(square) && square !== selected) {
                setSelected(square as Square)
              } else {
                setSelected(null)
                if (premove) onPremove?.(null)
              }
              return
            }
            if (!interactive) return
            if (selected && tryMove(selected, square as Square) !== 'illegal') {
              setSelected(null)
            } else if (ownsPiece(square) && square !== selected) {
              setSelected(square as Square)
            } else {
              setSelected(null)
            }
          },
          squareRenderer: ({ square, children }) => (
            <div style={{ width: '100%', height: '100%', position: 'relative', ...squareStyles[square] }}>
              {children}
              {rings[square] && <span className="square-ring" style={{ borderColor: rings[square] }} />}
              {badge?.square === square && (
                <span
                  className={badgeClass(square)}
                  style={{ background: GRADE_META[badge.classification].color }}
                  title={GRADE_META[badge.classification].label}
                >
                  {GRADE_META[badge.classification].symbol}
                </span>
              )}
            </div>
          ),
        }}
      />
      {/* Over the arrows, which are drawn over the squares: a number under an arrow couldn't be read. */}
      {labels && (
        <div className="board-labels" aria-hidden>
          {Object.entries(labels).flatMap(([square, all]) => all.map((label, nth) => {
            const { column, row } = place(square)
            const where = { '--column': column, '--row': row, '--nth': nth, background: label.colour } as CSSProperties
            return <span key={`${square} ${label.text}`} style={where}>{label.text}</span>
          }))}
        </div>
      )}
      {caption && <div className="board-caption">{caption}</div>}
      {promotion && (
        <div className="promotion" role="dialog" aria-label="Choose a piece to promote to">
          <div className="promotion-choices">
            {(['q', 'r', 'b', 'n'] as const).map((piece) => {
              const code = `${mover}${piece.toUpperCase()}`
              return (
                <button
                  key={piece}
                  onClick={() => {
                    onMove(promotion.from + promotion.to + piece)
                    setPromotion(null)
                  }}
                >
                  {pieces[code]()}
                </button>
              )
            })}
          </div>
          <button className="link" onClick={() => setPromotion(null)}>
            Cancel
          </button>
        </div>
      )}
    </div>
  )
}
