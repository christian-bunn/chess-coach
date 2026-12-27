import { Chess } from 'chess.js'
import type { FocusEvent, MouseEvent } from 'react'
import type { Analysis, Eval } from '../../api'
import { formatEval } from '../../board/grades'
import { Button, Callout, Failed } from '../../ui'
import { startOf, withNumbers } from './tree'
import type { useEngine, useThreat } from './useEngine'

const LINES = 3
const MOVES = 7 // of each line, which is as far as anyone reads

/** The moves can't go on: mate, stalemate, or nothing left to mate with. A draw by repetition or by 50 quiet moves
 * isn't one of these, since there's still a position to look at. */
export const isDone = (game: Chess) => game.isCheckmate() || game.isStalemate() || game.isInsufficientMaterial()

/** Who's better, in words. */
export function verdict(game: Chess, ev: Eval | undefined): string {
  if (game.isCheckmate()) return `Checkmate. ${game.turn() === 'w' ? 'Black' : 'White'} wins.`
  if (game.isStalemate()) return 'Stalemate: no legal move, and no check. A draw.'
  if (game.isInsufficientMaterial()) return 'A draw: neither side has enough left to checkmate.'
  if (!ev) return 'Thinking…'
  const side = ev.white_win >= 50 ? 'White' : 'Black'
  if (ev.mate) return `${side} can force checkmate in ${Math.abs(ev.mate)}.`
  const chance = Math.max(ev.white_win, 100 - ev.white_win)
  if (chance >= 90) return `${side} is winning.`
  if (chance >= 70) return `${side} is clearly better.`
  if (chance >= 57) return `${side} is a little better.`
  return 'About even.'
}

/** A draw either side could claim here, though the pieces could play on. */
function claim(game: Chess): string | null {
  if (isDone(game)) return null
  if (game.isThreefoldRepetition()) return 'This position has come up three times, so in a game it would be a draw.'
  if (game.isDrawByFiftyMoves()) return 'There have been 50 moves each with nothing taken and no pawn moved, so in a game it would be a draw.'
  return null
}

function threatText(game: Chess, { threat, error }: ReturnType<typeof useThreat>): string {
  const [mover, other] = game.turn() === 'w' ? ['White', 'Black'] : ['Black', 'White']
  if (game.inCheck()) return `${mover} is in check, and that has to be answered first.`
  if (error) return error
  if (threat === undefined) return 'Looking for a threat…'
  return threat ? `${other} threatens ${threat.san}.` : `${other} isn’t threatening to win anything here.`
}

/** The engine's top moves in the position on the board. Pointing at a move shows the position it leads to; clicking it
 * plays the line up to there. */
export function EngineLines({ game, engine, shown, onShow, onPlay, onPreview, threat, threatShown, onThreat, asking, onAsk }: {
  game: Chess
  engine: ReturnType<typeof useEngine>
  shown: boolean
  onShow: (shown: boolean) => void
  /** Moves to play one after another (UCI). */
  onPlay: (moves: string[]) => void
  /** Moves to show on the board for now, or null to stop. */
  onPreview: (moves: string[] | null) => void
  threat: ReturnType<typeof useThreat>
  threatShown: boolean
  onThreat: (shown: boolean) => void
  /** Whether the next move made is a question: why not this one? */
  asking: boolean
  onAsk: (asking: boolean) => void
}) {
  const { analysis, before, error, retry } = engine
  const done = isDone(game)
  const draw = claim(game)
  // The engine turned the position down: asking again won't change that.
  const refused = error?.includes("can't come up")
  // It has nothing to suggest once a fifth repetition or 75 quiet moves have ended the game.
  const listed = shown && !done && analysis?.lines.length !== 0
  const lines: (Analysis['lines'][number] | null)[] = Array.from({ length: LINES }, (_, i) => analysis?.lines[i] ?? null)
  return (
    <section className="analyse-engine" aria-label="What the engine thinks">
      <div className="analyse-verdict">
        <h2>
          {shown || done ? verdict(game, (analysis ?? before)?.eval) : 'What would you play?'}
          {shown && !done && analysis?.depth && (
            <small className="muted" title="How many moves ahead the engine looked, counting each side’s"> Depth {analysis.depth}</small>
          )}
        </h2>
        <Button size="small" variant="quiet" icon="eye" aria-pressed={shown} title="Engine on or off (L)" onClick={() => onShow(!shown)}>
          {shown ? 'Hide the engine' : 'Show the engine'}
        </Button>
      </div>
      {draw && <p className="muted">{draw}</p>}
      {shown && refused ? (
        <Callout tone="info" title="The engine can’t look at this one">This position can’t come up in a game.</Callout>
      ) : shown && error ? <Failed error={error} onRetry={retry} /> : listed && (
        <ol className="analyse-lines" aria-busy={!analysis} onMouseLeave={() => onPreview(null)}>
          {lines.map((line, i) => (
            <li key={i}>
              {line ? <EngineLine game={game} line={line} onPlay={onPlay} onPreview={onPreview} /> : <span className="analyse-line-empty" />}
            </li>
          ))}
        </ol>
      )}
      {!done && (
        <div className="analyse-buttons">
          <Button size="small" icon="bulb" aria-pressed={asking} title="Ask what’s wrong with a move (W)" onClick={() => onAsk(!asking)}>
            Why not…?
          </Button>
          <Button size="small" variant="quiet" icon="flag" aria-pressed={threatShown} title="What’s threatened (X)" onClick={() => onThreat(!threatShown)}>
            {threatShown ? 'Hide the threat' : 'Show the threat'}
          </Button>
          {listed && analysis && !engine.isDeep && !error && (
            <Button
              size="small" variant="quiet" icon="search" disabled={engine.deepening} onClick={engine.deeper}
              title="Let the engine think about this position for longer"
            >
              {engine.deepening ? 'Looking deeper…' : 'Look deeper'}
            </Button>
          )}
        </div>
      )}
      {threatShown && !done && <p className="analyse-threat" role="status">{threatText(game, threat)}</p>}
    </section>
  )
}

function EngineLine({ game, line, onPlay, onPreview }: {
  game: Chess
  line: Analysis['lines'][number]
  onPlay: (moves: string[]) => void
  onPreview: (moves: string[] | null) => void
}) {
  const shown = line.pv.slice(0, MOVES)
  const ahead = new Chess(game.fen())
  const moves = shown.map((san) => ahead.move(san).lan)
  const labels = withNumbers(shown, startOf(game))
  return (
    <div className="analyse-line">
      <b className={line.eval.white_win >= 50 ? 'white' : 'black'}>{formatEval(line.eval)}</b>
      <span>
        {shown.map((_, i) => {
          const upTo = moves.slice(0, i + 1)
          return (
            <button
              key={i} type="button" onClick={() => onPlay(upTo)} title={i === 0 ? 'Play this move' : 'Play the line up to here'}
              // Only when the mouse itself moves: after a click the next line's moves arrive under a mouse that hasn't.
              onMouseMove={(e: MouseEvent) => (e.movementX || e.movementY) && onPreview(upTo)}
              onFocus={(e: FocusEvent) => e.currentTarget.matches(':focus-visible') && onPreview(upTo)}
              onBlur={() => onPreview(null)}
            >
              {labels[i]}
            </button>
          )
        })}
      </span>
    </div>
  )
}
