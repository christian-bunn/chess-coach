import { useState } from 'react'
import { gameFrom, pgnOf, type ReviewSnapshot } from '../board/game'
import { Button, Icon } from '../ui'
import { copyText, downloadText } from '../ui/share'
import { headersOf } from './review'

export interface ExportProps {
  review: ReviewSnapshot
  /** How many of its moves are on the board. */
  at: number
  /** What's known about the game, on top of what the review says: White, Black, Date, Result. */
  headers?: Record<string, string | null | undefined>
  /** The game's own page on Chess.com or Lichess. */
  link?: { href: string; label: string } | null
}

/** Taking the game somewhere else: its moves as PGN, the position on the board as FEN, and its page on the site it's
 * from. */
export function Export({ review, at, headers, link }: ExportProps) {
  const [said, setSaid] = useState('')
  const moves = review.plies.map((p) => p.uci)
  const all = { ...headersOf(review), ...headers }
  const pgn = () => pgnOf(moves, { fen: review.fen, headers: all })
  const copy = async (text: string, what: string) => setSaid((await copyText(text)) ? `${what} copied.` : "The browser wouldn't copy it.")
  const filename = `${[all.Date?.replaceAll('.', '-'), all.White, 'v', all.Black].filter(Boolean).join(' ').replace(/[^\p{L}\p{N} _-]/gu, '')}.pgn`
  return (
    <section className="rev-export" aria-label="Take it with you">
      <h3>Take it with you</h3>
      <div className="rev-buttons">
        <Button size="small" icon="copy" onClick={() => void copy(pgn(), 'The game')} title="Every move, as PGN">Copy PGN</Button>
        <Button size="small" icon="download" onClick={() => downloadText(filename, pgn(), 'application/x-chess-pgn')}>Download PGN</Button>
        <Button
          size="small" icon="copy" title="The position on the board, as FEN"
          onClick={() => void copy(gameFrom(moves.slice(0, at), review.fen).fen(), 'The position')}
        >
          Copy position
        </Button>
        {link && (
          <a className="btn quiet small" href={link.href} target="_blank" rel="noreferrer"><Icon name="outside" />{link.label}</a>
        )}
      </div>
      <p className="muted" role="status">{said}</p>
    </section>
  )
}
