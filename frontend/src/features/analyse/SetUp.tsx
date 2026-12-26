import { usePieces } from '../../board/pieces'
import { useEffect, useRef, useState } from 'react'
import { api, type OpeningLine } from '../../api'
import { Button, Callout, Icon, Tabs } from '../../ui'
import type { Editor } from './useEditor'
import { parse, type Pasted } from './line'
import { treeOf, type Tree } from './tree'

type Way = 'pieces' | 'paste' | 'opening'
const PIECES = ['K', 'Q', 'R', 'B', 'N', 'P']
const NAMES: Record<string, string> = { K: 'king', Q: 'queen', R: 'rook', B: 'bishop', N: 'knight', P: 'pawn' }

/** Putting something on the analysis board: pieces one by one, a pasted position or game, or a named opening. */
export function SetUp({ way, onWay, editor, onReady, onCancel }: {
  way: Way
  onWay: (way: Way) => void
  editor: Editor
  /** `note` is something the student should know about what's on the board. */
  onReady: (tree: Tree, note?: string) => void
  onCancel: () => void
}) {
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setError(null), [way, editor.pieces, editor.turn, editor.castling])
  // Reading a game can take a moment. If they've gone on to something else by then, it's too late.
  const asked = useRef(0)
  useEffect(() => () => void asked.current++, [way])
  const use = async (make: () => Pasted | Promise<Pasted>) => {
    const mine = ++asked.current
    setError(null)
    try {
      const { tree, note } = await make()
      if (mine === asked.current) onReady(tree, note)
    } catch (e) {
      if (mine === asked.current) setError((e as Error).message)
    }
  }
  return (
    <section className="analyse-setup" aria-label="Set up the board">
      <div className="analyse-verdict">
        <h2>Set up the board</h2>
        <Button size="small" variant="quiet" icon="cross" onClick={onCancel}>Cancel</Button>
      </div>
      <Tabs
        options={[{ id: 'pieces', label: 'Place pieces' }, { id: 'paste', label: 'Paste' }, { id: 'opening', label: 'Opening' }]}
        value={way} onChange={onWay} label="How to set it up"
      />
      {way === 'pieces' && <Position editor={editor} onUse={() => use(() => ({ tree: editor.tree() }))} />}
      {way === 'paste' && <Paste onUse={(text) => use(() => parse(text))} />}
      {way === 'opening' && <FindOpening onPick={(o) => onReady(treeOf(o.moves))} />}
      {error && <Callout tone="bad" title="Not quite">{error}</Callout>}
    </section>
  )
}

/** The pieces to choose from. On a phone it's under the board, so choosing and placing are on one screen. */
export function Palette({ editor: { chosen, choose } }: { editor: Editor }) {
  const drawn = usePieces()
  return (
    <div className="analyse-palette" role="group" aria-label="Pieces">
      {(['w', 'b'] as const).flatMap((side) => PIECES.map((p) => {
        const name = `${side === 'w' ? 'White' : 'Black'} ${NAMES[p]}`
        return (
          <button
            key={side + p} type="button" aria-pressed={chosen === side + p} onClick={() => choose(side + p)} title={name} aria-label={name}
          >
            {drawn[side + p]()}
          </button>
        )
      }))}
      <button type="button" className="analyse-eraser" aria-pressed={chosen === null} onClick={() => choose(null)}>
        <Icon name="cross" /> Remove pieces
      </button>
    </div>
  )
}

const CASTLING = { K: 'White, king’s side', Q: 'White, queen’s side', k: 'Black, king’s side', q: 'Black, queen’s side' }

function Position({ editor, onUse }: { editor: Editor; onUse: () => void }) {
  const { turn, setTurn, castling, possible, allowCastling, start, clear } = editor
  return (
    <>
      <p className="muted">Choose a piece, then tap the squares it goes on. Tap it there again to take it off.</p>
      <div className="rev-wide"><Palette editor={editor} /></div>
      <Tabs options={[{ id: 'w', label: 'White to move' }, { id: 'b', label: 'Black to move' }]} value={turn} onChange={setTurn} label="Whose move it is" />
      {possible && (
        <fieldset className="analyse-castling">
          <legend>Can still castle</legend>
          {([...possible] as (keyof typeof CASTLING)[]).map((right) => (
            <label key={right} className="games-tick">
              <input type="checkbox" checked={castling.includes(right)} onChange={(e) => allowCastling(right, e.target.checked)} />
              {CASTLING[right]}
            </label>
          ))}
        </fieldset>
      )}
      <div className="analyse-buttons">
        <Button variant="primary" icon="check" onClick={onUse}>Use this position</Button>
        <Button onClick={start}>All the pieces</Button>
        <Button onClick={clear}>Empty board</Button>
      </div>
    </>
  )
}

function Paste({ onUse }: { onUse: (text: string) => void }) {
  const [text, setText] = useState('')
  return (
    <form className="analyse-setup" onSubmit={(e) => { e.preventDefault(); onUse(text) }}>
      <label className="analyse-paste">
        A position (FEN) or a game (PGN)
        <textarea
          rows={7} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} autoFocus
          placeholder={'1. e4 e5 2. Nf3 Nc6 3. c3\n\nor\n\n8/8/8/4k3/8/8/4P3/4K3 w - - 0 1'}
        />
      </label>
      <div className="analyse-buttons">
        <Button type="submit" variant="primary" icon="check" disabled={!text.trim()}>Put it on the board</Button>
      </div>
    </form>
  )
}

function FindOpening({ onPick }: { onPick: (opening: OpeningLine) => void }) {
  const [text, setText] = useState('')
  const [found, setFound] = useState<OpeningLine[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (text.trim().length < 2) {
      setFound(null)
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setError(null)
      api.openings.search(text, controller.signal).then(setFound, (e: Error) => {
        if (!controller.signal.aborted) setError(e.message)
      })
    }, 150)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [text])
  return (
    <>
      <input
        type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ponziani, Caro-Kann, C44…" autoFocus
        aria-label="Name of an opening"
      />
      {error && <Callout tone="bad" title="That didn't work">{error}</Callout>}
      {found?.length === 0 && <p className="muted">No opening by that name.</p>}
      <ul className="analyse-openings-found">
        {found?.map((o) => (
          <li key={o.pgn}>
            <button type="button" onClick={() => onPick(o)}>
              <strong>{o.name}</strong>
              <span className="muted">{o.pgn}</span>
            </button>
          </li>
        ))}
      </ul>
    </>
  )
}
