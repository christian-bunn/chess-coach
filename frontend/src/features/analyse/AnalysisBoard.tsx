import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type OpeningPosition } from '../../api'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf, type Side } from '../../board/game'
import { useMoveKeys } from '../../board/useMoveKeys'
import { StepButtons } from '../../board/StepButtons'
import '../../review/review.css'
import { Link, navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button, Callout } from '../../ui'
import { isTyping } from '../../ui/keys'
import { copyText, downloadText } from '../../ui/share'
import { AnalyseTabs } from './AnalyseTabs'
import { EngineLines, isDone } from './EngineLines'
import { fromQuery, toQuery } from './line'
import { LineButtons, MoveTree, WaysOn } from './MoveTree'
import { Saved } from './Saved'
import { Palette, SetUp } from './SetUp'
import {
  EMPTY, FULL, back, boardOf, forward, goTo, labelOf, last, lineOf, pathTo, pgnOfTree, play, played, startOf, step, withNumbers, type Tree,
} from './tree'
import { useEditor } from './useEditor'
import { useEngine, useThreat, useWhyNot } from './useEngine'
import { Asking, WhyNot, type Looking } from './WhyNot'

interface Shown {
  tree: Tree
  side: Side
}

/** What was on the board last, so a look at another page doesn't clear it. */
let kept: Shown | null = null

const ENGINE_KEY = 'chess-coach.analyse-engine'
const engineWanted = () => {
  try {
    return localStorage.getItem(ENGINE_KEY) !== 'off'
  } catch {
    return true
  }
}

const BOOK_MOVES = 5 // listed before "more"
const IN_BOOK = 30 // moves; no named opening is longer
const placeOf = (tree: Tree) => `${tree.fen ?? ''}|${played(tree).join()}`
const addressOf = ({ tree, side }: Shown) => `/analyse${toQuery(tree, side)}`

/** The analysis board: move for both sides, go back and try something else, and see what the engine thinks. */
export function AnalysisBoard() {
  const { query } = useRoute()
  const { playFrom } = useApp()
  const asked = (): Shown => ({ tree: fromQuery(query), side: query.get('side') === 'black' ? 'black' : 'white' })
  const [{ tree, side }, setBoard] = useState(() => (query.size === 0 && kept ? kept : asked()))
  const [glide, setGlide] = useState(false)
  const [engineOn, setEngineOn] = useState(engineWanted)
  const [threatOn, setThreatOn] = useState(false)
  const [settingUp, setSettingUp] = useState<'pieces' | 'paste' | 'opening' | null>(null)
  const editor = useEditor()
  const [told, setTold] = useState<{ about: 'position' | 'game'; ok: boolean } | null>(null)
  // Something to say about the moves on the board, until they change.
  const [note, setNote] = useState<{ moves: Tree['moves']; text: string } | null>(null)
  // Why not this move? `asking`: the next move made is a question (a link can ask for that, with ?ask=1). `question`:
  // the move asked about, in the position it would be played in, and the move to go back to if that's where it came
  // from. It's never in the address: a reload shows the board, not an answer.
  const [asking, setAsking] = useState(() => query.has('ask'))
  const [question, setQuestion] = useState<{ place: string; uci: string; from?: number } | null>(null)
  const [looking, setLooking] = useState<Looking>({ line: 'asked', at: 1 })
  const address = addressOf({ tree, side })

  // The address follows the board, so a reload or a bookmark brings it back; and a new address changes the board.
  const written = useRef<string | null>(null)
  const write = (to: string, replace: boolean) => {
    written.current = to
    navigate(to, { replace })
  }
  useEffect(() => {
    kept = { tree, side }
    const timer = setTimeout(() => write(address, true), 250)
    return () => clearTimeout(timer)
  }, [tree, side])
  useEffect(() => {
    // Analyse in the menu, with a board already here: it stays, and the address says what's on it again.
    if (query.size === 0) {
      write(address, true)
      return
    }
    const now = window.location.hash.slice(1)
    if (now === written.current) return
    written.current = now
    setGlide(false)
    setBoard(asked())
    setSettingUp(null)
    setQuestion(null)
    setAsking(query.has('ask'))
  }, [query])

  const line = useMemo(() => lineOf(tree), [tree])
  const here = useMemo(() => played(tree), [tree])
  const any = tree.moves.length > 1
  const key = placeOf(tree)
  const game = useMemo(() => boardOf(tree), [tree])
  const done = isDone(game)
  const engine = useEngine(here, tree.fen, engineOn && !settingUp)
  const best = engineOn && !settingUp ? engine.analysis?.lines[0] : undefined
  const threat = useThreat(here, tree.fen, threatOn && !settingUp && !done && !game.inCheck())

  // Moves of the engine's being looked at, not played. They belong to one position, so they go when it does.
  const [ahead, setAhead] = useState<{ key: string; moves: string[] } | null>(null)
  useEffect(() => setAhead(null), [key, engineOn])
  const preview = ahead?.key === key && best ? ahead.moves : null
  const previewed = useMemo(() => (preview ? gameFrom([...here, ...preview], tree.fen) : null), [preview])

  // The question belongs to one position too, and so does its answer.
  const open = question?.place === key && !settingUp ? question : null
  const why = useWhyNot(here, tree.fen, open?.uci ?? null)
  const askedLine = open ? (looking.line === 'better' ? why.answer?.better : why.answer?.line)?.map((m) => m.uci) ?? [open.uci] : null
  const askedMoves = askedLine?.slice(0, looking.at)
  const askedGame = useMemo(() => (askedMoves ? gameFrom([...here, ...askedMoves], tree.fen) : null), [key, askedMoves?.join()])
  const askedLabel = useMemo(
    () => (open ? withNumbers([gameFrom([...here, open.uci], tree.fen).history().at(-1)!], startOf(game))[0] : ''), [key, open?.uci],
  )
  const point = open && looking.point !== undefined ? why.answer?.points[looking.point] : undefined

  // The opening it's in and the book's moves from here, if it started from the beginning.
  const [book, setBook] = useState<(OpeningPosition & { key: string }) | null>(null)
  const early = here.slice(0, IN_BOOK).join(',')
  useEffect(() => {
    if (tree.fen) {
      setBook(null)
      return
    }
    const controller = new AbortController()
    api.openings.explore(early ? early.split(',') : [], controller.signal).then(
      (found) => setBook({ ...found, key: `|${early}` }),
      () => !controller.signal.aborted && setBook(null),
    )
    return () => controller.abort()
  }, [early, tree.fen])

  /** Put this on the board as a step of its own, so the browser's Back brings back what was there. */
  const show = (next: Tree, about?: string) => {
    write(address, true)
    write(addressOf({ tree: next, side }), false)
    setGlide(false)
    setBoard({ tree: next, side })
    setNote(about ? { moves: next.moves, text: about } : null)
    setSettingUp(null)
    setQuestion(null)
    setAsking(false)
  }
  // The same functions from one step to the next, which the list of moves counts on.
  const go = useCallback((to: (t: Tree) => Tree) => {
    setGlide(false)
    setQuestion(null)
    setBoard((b) => ({ ...b, tree: to(b.tree) }))
  }, [])
  /** Ask about a move in the position on the board, or, by its place among the moves, about one that's been played. */
  const ask = (uci: string) => {
    setAhead(null)
    setGlide(true)
    setAsking(false)
    setLooking({ line: 'asked', at: 1 })
    setQuestion({ place: key, uci })
  }
  const askAbout = (id: number) => {
    const before = goTo(tree, tree.moves[id].parent)
    setAhead(null)
    setGlide(false)
    setAsking(false)
    setLooking({ line: 'asked', at: 1 })
    setBoard((b) => ({ ...b, tree: before }))
    setQuestion({ place: placeOf(before), uci: tree.moves[id].uci, from: tree.at })
  }
  const chosen = useRef<((id: number) => void) | null>(null)
  chosen.current = asking ? askAbout : null
  const goToMove = useCallback((id: number) => (id > 0 && chosen.current ? chosen.current(id) : go((t) => goTo(t, id))), [go])
  const look = (to: Looking) => {
    setGlide(false)
    setLooking({ ...to, at: Math.max(0, to.at) })
  }
  const closeQuestion = () => {
    const from = open?.from
    if (from !== undefined) go((t) => goTo(t, from))
    else go((t) => t)
  }
  /** The move asked about becomes one of the moves tried here, with what follows it if that's wanted too. */
  const addAsked = (withLine: boolean) => {
    if (!open) return
    const next = play(tree, withLine && why.answer ? why.answer.line.map((m) => m.uci) : [open.uci])
    if (!next) {
      setNote({ moves: tree.moves, text: FULL })
      return
    }
    go(() => goTo(next, pathTo(next)[here.length]))
  }
  const stepTo = (ply: number) => go((t) => step(t, ply))
  const playAll = (ucis: string[]) => {
    const next = play(tree, ucis)
    setAhead(null)
    if (!next) {
      setNote({ moves: tree.moves, text: FULL })
      return
    }
    setQuestion(null)
    setBoard((b) => ({ ...b, tree: next }))
    setGlide(true)
  }
  const move = (uci: string) => (asking ? ask(uci) : playAll([uci]))
  const showEngine = (shown: boolean) => {
    setEngineOn(shown)
    try {
      localStorage.setItem(ENGINE_KEY, shown ? 'on' : 'off')
    } catch {
      // not remembered; fine
    }
  }

  // While a question is open, the keys and the buttons under the board step through its line.
  const stepAsked = (at: number) => look({ line: looking.line, at: Math.min(askedLine?.length ?? 0, at) })
  useMoveKeys(settingUp ? null : open ? {
    back: () => stepAsked(looking.at - 1),
    forward: () => stepAsked(looking.at + 1),
    first: () => stepAsked(0),
    last: () => stepAsked(Infinity),
  } : {
    back: () => go(back),
    forward: () => go(forward),
    first: () => goToMove(0),
    last: () => go(last),
  })
  const keys = useRef<Record<string, () => void>>({})
  keys.current = settingUp ? {} : open ? { w: closeQuestion } : {
    w: () => setAsking(!asking),
    l: () => showEngine(!engineOn),
    x: () => setThreatOn(!threatOn),
    ' ': () => best && !asking && move(best.uci),
  }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      const does = keys.current[e.key.toLowerCase()]
      if (!does || isTyping(e) || e.repeat) return
      if (e.key === ' ' && (e.target as HTMLElement).closest?.('button, a, summary')) return
      // Taken before the board sees it: Space would pick up a piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      does()
    }
    // A button that was clicked with the mouse lets go of the keyboard, so Space goes back to playing a move. (`detail`
    // is 0 when it was pressed with a key.)
    const clicked = (e: MouseEvent) => {
      const button = (e.target as HTMLElement).closest?.('button')
      if (e.detail > 0 && button && button === document.activeElement && !button.closest('dialog')) button.blur()
    }
    window.addEventListener('keydown', pressed, true)
    window.addEventListener('click', clicked)
    return () => {
      window.removeEventListener('keydown', pressed, true)
      window.removeEventListener('click', clicked)
    }
  }, [])

  const setUp = (way: 'pieces' | 'paste' | 'opening') => {
    editor.open(game.fen())
    setSettingUp(way)
    setQuestion(null)
    setAsking(false)
  }
  const copy = async (about: 'position' | 'game') => setTold({ about, ok: await copyText(about === 'position' ? game.fen() : pgnOfTree(tree)) })
  useEffect(() => {
    if (!told) return
    const timer = setTimeout(() => setTold(null), 2000)
    return () => clearTimeout(timer)
  }, [told])
  const copyLabel = (about: 'position' | 'game') => (told?.about !== about ? `Copy the ${about}` : told.ok ? 'Copied' : 'Couldn’t copy')

  const lastMove = (askedMoves?.length ? askedMoves : preview ?? here).at(-1)
  const arrow = (uci: string, color: string) => ({ startSquare: uci.slice(0, 2), endSquare: uci.slice(2, 4), color })
  const board: BoardProps =
    settingUp === 'pieces'
      ? {
          game: editor.game(), orientation: side, interactive: false, userColor: 'both', lastMove: null, badge: null, arrows: [],
          onMove: () => {}, onSquare: editor.put, animate: false,
        }
      : askedGame ? {
          game: askedGame, orientation: side, interactive: false, userColor: 'both', lastMove: lastMove ? squaresOf(lastMove) : null, badge: null,
          arrows: (point?.arrows ?? []).map(([from, to]) => arrow(from + to, looking.line === 'better' ? BEST_ARROW : THREAT_ARROW)),
          marks: Object.fromEntries((point?.squares ?? []).map((square) => [square, 'info' as const])),
          onMove: () => {}, animate: glide,
        }
      : {
          game: previewed ?? game, orientation: side, interactive: !previewed, userColor: 'both', lastMove: lastMove ? squaresOf(lastMove) : null,
          badge: null,
          arrows: previewed ? [] : [...(best ? [arrow(best.uci, BEST_ARROW)] : []), ...(threat.threat ? [arrow(threat.threat.uci, THREAT_ARROW)] : [])],
          onMove: move, animate: glide && !previewed,
        }
  const steps = (
    <div className="analyse-steps">
      {askedLine ? (
        <StepButtons at={Math.min(looking.at, askedLine.length)} of={askedLine.length} onStep={stepAsked} label="Step through the line" />
      ) : (
        <>
          <StepButtons at={here.length} of={line.length} onStep={stepTo} />
          <WaysOn tree={tree} onGo={goToMove} />
        </>
      )}
    </div>
  )
  const opening = tree.fen ? null : book?.opening
  return (
    <BoardStage
      title="Analysis board"
      meta={<AnalyseTabs at="board" />}
      board={board}
      onFlip={(facing) => setBoard((b) => ({ ...b, side: facing }))}
      evaluation={settingUp ? null : engineOn ? (engine.analysis ?? engine.before)?.eval ?? null : null}
      under={
        settingUp === 'pieces' ? <div className="rev-narrow"><Palette editor={editor} /></div>
          : !settingUp && (
            <div className="rev-narrow">
              {asking && !done && <p className="muted">Make the move you’re wondering about.</p>}
              {steps}
            </div>
          )
      }
    >
      {settingUp ? (
        <SetUp way={settingUp} onWay={setSettingUp} editor={editor} onReady={show} onCancel={() => setSettingUp(null)} />
      ) : (
        <>
          {asking && <Asking over={done} onCancel={() => setAsking(false)} />}
          {open ? (
            <WhyNot
              label={askedLabel} why={why} looking={looking} onLook={look}
              known={tree.moves[tree.at].next.some((id) => tree.moves[id].uci === open.uci)}
              onAdd={addAsked} onClose={closeQuestion}
              onAnother={() => {
                setQuestion(null)
                setAsking(true)
              }}
            />
          ) : (
            <EngineLines
              game={game} engine={engine} shown={engineOn} onShow={showEngine}
              onPlay={(ucis) => (asking && ucis.length === 1 ? ask(ucis[0]) : playAll(ucis))}
              onPreview={(ucis) => {
                // Coming back from a look ahead isn't a move, so nothing glides and nothing clicks.
                if (ucis) setGlide(false)
                // The mouse says where it is many times over; only a different move is news.
                setAhead((now) => (now && ucis && now.key === key && now.moves.join() === ucis.join() ? now : ucis && { key, moves: ucis }))
              }}
              threat={threat} threatShown={threatOn} onThreat={setThreatOn} asking={asking} onAsk={setAsking}
            />
          )}
          <section className="analyse-moves" aria-label="Moves">
            {opening && <p className="opening-name">{opening.name}</p>}
            {any ? <MoveTree tree={tree} onGo={goToMove} /> : (
              <p className="muted">Move the pieces for both sides, or set up a position to look at.</p>
            )}
            {note?.moves === tree.moves && <Callout tone="info">{note.text}</Callout>}
            <div className="rev-wide">{steps}</div>
            {tree.at > 0 && !asking && !open && (
              <div className="analyse-buttons">
                <Button size="small" variant="quiet" icon="bulb" title="What the engine makes of this move" onClick={() => askAbout(tree.at)}>
                  Why not {labelOf(tree, tree.at)}?
                </Button>
              </div>
            )}
            {any && <LineButtons tree={tree} onGo={go} onChange={(change) => show(change(tree))} />}
            {!tree.fen && here.length <= IN_BOOK && book && book.moves.length > 0 && (
              <BookMoves
                moves={book.moves} ready={book.key === key} start={{ move: game.moveNumber(), black: game.turn() === 'b' }} onPlay={move}
              />
            )}
            {!tree.fen && (
              <Link
                className="analyse-explorer"
                to={`/learn/explorer${here.length ? `?moves=${here.join()}&at=${here.length}` : ''}`}
              >
                Open in the explorer
              </Link>
            )}
          </section>
          <section className="analyse-tools" aria-label="What to do with this position">
            {!game.isGameOver() && (here.length > 0 || tree.fen) && (
              <div className="analyse-play">
                <span>Play on from here as</span>
                {(['white', 'black'] as const).map((as) => (
                  <Button
                    key={as} size="small" icon="pawn"
                    onClick={() => playFrom({ fen: tree.fen, moves: here, side: as, name: 'position on your analysis board', back: address })}
                  >
                    {as === 'white' ? 'White' : 'Black'}
                  </Button>
                ))}
              </div>
            )}
            <div className="analyse-buttons">
              <Button size="small" icon="layers" onClick={() => setUp('pieces')}>Set up a position</Button>
              <Button size="small" icon="upload" onClick={() => setUp('paste')} title="Put a position (FEN) or a game (PGN) on the board">Paste</Button>
              <Button size="small" icon="book" onClick={() => setUp('opening')}>Find an opening</Button>
              <Button
                size="small" variant="quiet" icon={told?.about === 'position' && told.ok ? 'check' : 'save'} onClick={() => void copy('position')}
                title="The position as one line of text (FEN), for other chess programs"
              >
                {copyLabel('position')}
              </Button>
              {any && (
                <>
                  <Button
                    size="small" variant="quiet" icon={told?.about === 'game' && told.ok ? 'check' : 'save'} onClick={() => void copy('game')}
                    title="The moves as text (PGN), for other chess programs"
                  >
                    {copyLabel('game')}
                  </Button>
                  <Button
                    size="small" variant="quiet" icon="download" title="The moves as a PGN file"
                    onClick={() => downloadText('analysis.pgn', pgnOfTree(tree), 'application/x-chess-pgn')}
                  >
                    Download
                  </Button>
                </>
              )}
              {(any || tree.fen) && <Button size="small" variant="quiet" icon="refresh" onClick={() => show(EMPTY)}>Start again</Button>}
            </div>
            <Saved address={address} suggested={opening?.name ?? (tree.fen ? 'Set-up position' : 'Analysis')} empty={!any && !tree.fen} />
          </section>
        </>
      )}
    </BoardStage>
  )
}

/** What the openings book plays from here, the most travelled first. */
function BookMoves({ moves, ready, start, onPlay }: {
  moves: OpeningPosition['moves']
  /** False while the moves for a new position are on their way: these are the last one's. */
  ready: boolean
  start: { move: number; black: boolean }
  onPlay: (uci: string) => void
}) {
  const [all, setAll] = useState(false)
  return (
    <div className="analyse-book" aria-busy={!ready}>
      <h3>In the openings book</h3>
      <ul>
        {(all ? moves : moves.slice(0, BOOK_MOVES)).map((m) => (
          <li key={m.uci}>
            <button type="button" disabled={!ready} onClick={() => onPlay(m.uci)} title={`${m.lines} named ${m.lines === 1 ? 'line goes' : 'lines go'} this way`}>
              <b>{ready ? withNumbers([m.san], start)[0] : m.san}</b>
              <span className="muted">{m.name}</span>
            </button>
          </li>
        ))}
      </ul>
      {moves.length > BOOK_MOVES && (
        <Button size="small" variant="quiet" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${moves.length - BOOK_MOVES} more`}</Button>
      )}
    </div>
  )
}
