import type { Chess } from 'chess.js'
import type { Analysis, Eval } from '../../api'
import { formatEval } from '../../board/grades'
import { Button, Failed } from '../../ui'
import type { useEngine } from './useEngine'

const LINES = 3
const MOVES = 7 // of each line, which is as far as anyone reads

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

/** "12. Nf3 Nc6 13. Bb5", from the position on `game`. */
function numberedFrom(game: Chess, sans: string[]): string {
  const white = game.turn() === 'w'
  return sans
    .map((san, i) => {
      const ply = i + (white ? 0 : 1)
      const number = game.moveNumber() + Math.floor(ply / 2)
      return ply % 2 === 0 ? `${number}. ${san}` : i === 0 ? `${number}... ${san}` : san
    })
    .join(' ')
}

/** The engine's top moves in the position on the board. Clicking one plays it. */
export function EngineLines({ game, engine, shown, onShow, onPlay }: {
  game: Chess
  engine: ReturnType<typeof useEngine>
  shown: boolean
  onShow: (shown: boolean) => void
  onPlay: (uci: string) => void
}) {
  const { analysis, before, error, retry } = engine
  const over = game.isGameOver()
  const lines: (Analysis['lines'][number] | null)[] = Array.from({ length: LINES }, (_, i) => analysis?.lines[i] ?? null)
  return (
    <section className="analyse-engine" aria-label="What the engine thinks">
      <div className="analyse-verdict">
        <h2>{shown || over ? verdict(game, (analysis ?? before)?.eval) : 'What would you play?'}</h2>
        <Button size="small" variant="quiet" icon="eye" aria-pressed={shown} onClick={() => onShow(!shown)}>
          {shown ? 'Hide the engine' : 'Show the engine'}
        </Button>
      </div>
      {error ? <Failed error={error} onRetry={retry} /> : shown && !over && (
        <ol className="analyse-lines" aria-busy={!analysis}>
          {lines.map((line, i) => (
            <li key={i}>
              {line ? (
                <button type="button" onClick={() => onPlay(line.uci)} title={`Play ${line.san}`}>
                  <b className={line.eval.white_win >= 50 ? 'white' : 'black'}>{formatEval(line.eval)}</b>
                  <span>{numberedFrom(game, line.pv.slice(0, MOVES))}</span>
                </button>
              ) : <span className="analyse-line-empty" />}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
