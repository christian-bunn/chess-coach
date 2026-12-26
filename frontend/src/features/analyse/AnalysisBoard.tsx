import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type OpeningPosition } from '../../api'
import { BEST_ARROW, THREAT_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, pgnOf, sans, squaresOf, type Side } from '../../board/game'
import { useMoveKeys } from '../../board/useMoveKeys'
import { Moves, StepButtons } from '../../review/Moves'
import '../../review/review.css'
import { Link, navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button } from '../../ui'
import { isTyping } from '../../ui/keys'
import { copyText, downloadText } from '../../ui/share'
import { AnalyseTabs } from './AnalyseTabs'
import { EngineLines, isDone } from './EngineLines'
import {
  EMPTY, across, boardOf, cut, drop, fromQuery, loses, movesOf, otherLine, play, played, promote, rejoin, step, toQuery, withNumbers,
  type Line,
} from './line'
import { Saved } from './Saved'
import { Palette, SetUp } from './SetUp'
import { useEditor } from './useEditor'
import { useEngine, useThreat } from './useEngine'

interface Shown {
  line: Line
  side: Side
}

/** What was on the board last, so a look at another page doesn't clear it. */
let last: Shown | null = null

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
const addressOf = ({ line, side }: Shown) => `/analyse${toQuery(line, side)}`

/** The analysis board: move for both sides, go back and try something else, and see what the engine thinks. */
export function AnalysisBoard() {
  const { query } = useRoute()
  const { playFrom } = useApp()
  const asked = (): Shown => ({ line: fromQuery(query), side: query.get('side') === 'black' ? 'black' : 'white' })
  const [{ line, side }, setBoard] = useState(() => (query.size === 0 && last ? last : asked()))
  const setLine = (change: (l: Line) => Line) => setBoard((b) => ({ ...b, line: change(b.line) }))
  const [glide, setGlide] = useState(false)
  const [engineOn, setEngineOn] = useState(engineWanted)
  const [threatOn, setThreatOn] = useState(false)
  const [settingUp, setSettingUp] = useState<'pieces' | 'paste' | 'opening' | null>(null)
  const editor = useEditor()
  const [told, setTold] = useState<{ about: 'position' | 'game'; ok: boolean } | null>(null)
  const address = addressOf({ line, side })

  // The address follows the board, so a reload or a bookmark brings it back; and a new address changes the board.
  const written = useRef<string | null>(null)
  const write = (to: string, replace: boolean) => {
    written.current = to
    navigate(to, { replace })
  }
  useEffect(() => {
    last = { line, side }
    const timer = setTimeout(() => write(address, true), 250)
    return () => clearTimeout(timer)
  }, [line, side])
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
  }, [query])

  const moves = movesOf(line)
  const here = played(line)
  const key = `${line.fen ?? ''}|${here.join()}`
  const game = useMemo(() => boardOf(line), [line])
  const done = isDone(game)
  const engine = useEngine(here, line.fen, engineOn && !settingUp)
  const best = engineOn && !settingUp ? engine.analysis?.lines[0] : undefined
  const threat = useThreat(here, line.fen, threatOn && !settingUp && !done && !game.inCheck())
  const list = useMemo(() => sans(moves, line.fen).map((san) => ({ san, grade: null })), [moves.join(), line.fen])
  const start = line.fen ? { move: Number(line.fen.split(' ')[5]) || 1, black: line.fen.split(' ')[1] === 'b' } : { move: 1, black: false }

  // Moves of the engine's being looked at, not played. They belong to one position, so they go when it does.
  const [ahead, setAhead] = useState<{ key: string; moves: string[] } | null>(null)
  useEffect(() => setAhead(null), [key, engineOn])
  const preview = ahead?.key === key && best ? ahead.moves : null
  const previewed = useMemo(() => (preview ? gameFrom([...here, ...preview], line.fen) : null), [preview])

  // The opening it's in and the book's moves from here, if it started from the beginning.
  const [book, setBook] = useState<(OpeningPosition & { key: string }) | null>(null)
  const early = here.slice(0, IN_BOOK).join(',')
  useEffect(() => {
    if (line.fen) {
      setBook(null)
      return
    }
    const controller = new AbortController()
    api.openings.explore(early ? early.split(',') : [], controller.signal).then(
      (found) => setBook({ ...found, key: `|${early}` }),
      () => !controller.signal.aborted && setBook(null),
    )
    return () => controller.abort()
  }, [early, line.fen])

  /** Put this on the board as a step of its own, so the browser's Back brings back what was there. */
  const show = (next: Line) => {
    write(address, true)
    write(addressOf({ line: next, side }), false)
    setGlide(false)
    setBoard({ line: next, side })
    setSettingUp(null)
  }
  const goTo = (to: (l: Line) => Line) => {
    setGlide(false)
    setLine(to)
  }
  const stepTo = (at: number) => goTo((l) => step(l, at))
  const playAll = (ucis: string[]) => {
    const next = ucis.reduce(play, line)
    if (loses(line, next)) show(next)
    else setLine(() => next)
    setGlide(true)
    setAhead(null)
  }
  const move = (uci: string) => playAll([uci])
  const showEngine = (shown: boolean) => {
    setEngineOn(shown)
    try {
      localStorage.setItem(ENGINE_KEY, shown ? 'on' : 'off')
    } catch {
      // not remembered; fine
    }
  }

  useMoveKeys(settingUp ? null : {
    back: () => goTo((l) => step(l, l.at - 1)),
    forward: () => goTo((l) => step(l, l.at + 1)),
    first: () => stepTo(0),
    last: () => goTo((l) => step(l, movesOf(l).length)),
  })
  const keys = useRef<Record<string, () => void>>({})
  keys.current = settingUp ? {} : {
    l: () => showEngine(!engineOn),
    x: () => setThreatOn(!threatOn),
    ' ': () => best && move(best.uci),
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
  }
  const pgn = () => pgnOf(moves, { fen: line.fen }).replace(/^\[\w+ "[?.]+"\]\n/gm, '').trim() + '\n'
  const copy = async (about: 'position' | 'game') => setTold({ about, ok: await copyText(about === 'position' ? game.fen() : pgn()) })
  useEffect(() => {
    if (!told) return
    const timer = setTimeout(() => setTold(null), 2000)
    return () => clearTimeout(timer)
  }, [told])
  const copyLabel = (about: 'position' | 'game') => (told?.about !== about ? `Copy the ${about}` : told.ok ? 'Copied' : 'Couldn’t copy')

  const lastMove = (preview ?? here).at(-1)
  const arrow = (uci: string, color: string) => ({ startSquare: uci.slice(0, 2), endSquare: uci.slice(2, 4), color })
  const board: BoardProps =
    settingUp === 'pieces'
      ? {
          game: editor.game(), orientation: side, interactive: false, userColor: 'both', lastMove: null, badge: null, arrows: [],
          onMove: () => {}, onSquare: editor.put, animate: false,
        }
      : {
          game: previewed ?? game, orientation: side, interactive: !previewed, userColor: 'both', lastMove: lastMove ? squaresOf(lastMove) : null,
          badge: null,
          arrows: previewed ? [] : [...(best ? [arrow(best.uci, BEST_ARROW)] : []), ...(threat.threat ? [arrow(threat.threat.uci, THREAT_ARROW)] : [])],
          onMove: move, animate: glide && !previewed,
        }
  const steps = <StepButtons at={line.at} of={moves.length} onStep={stepTo} />
  const opening = line.fen ? null : book?.opening
  return (
    <BoardStage
      title="Analysis board"
      meta={<AnalyseTabs at="board" />}
      board={board}
      evaluation={settingUp ? null : engineOn ? (engine.analysis ?? engine.before)?.eval ?? null : null}
      under={
        settingUp === 'pieces' ? <div className="rev-narrow"><Palette editor={editor} /></div>
          : !settingUp && <div className="rev-narrow">{steps}</div>
      }
    >
      {settingUp ? (
        <SetUp way={settingUp} onWay={setSettingUp} editor={editor} onReady={show} onCancel={() => setSettingUp(null)} />
      ) : (
        <>
          <EngineLines
            game={game} engine={engine} shown={engineOn} onShow={showEngine} onPlay={playAll}
            onPreview={(ucis) => {
              // Coming back from a look ahead isn't a move, so nothing glides and nothing clicks.
              if (ucis) setGlide(false)
              // The mouse says where it is many times over; only a different move is news.
              setAhead((now) => (now && ucis && now.key === key && now.moves.join() === ucis.join() ? now : ucis && { key, moves: ucis }))
            }}
            threat={threat} threatShown={threatOn} onThreat={setThreatOn}
          />
          <section className="analyse-moves" aria-label="Moves">
            {opening && <p className="opening-name">{opening.name}</p>}
            {moves.length === 0 ? (
              <p className="muted">Move the pieces for both sides, or set up a position to look at.</p>
            ) : (
              <Moves plies={list} current={line.at} onSelect={stepTo} start={start} />
            )}
            {line.side && (
              <OtherLine
                line={line} start={start} onGo={goTo} onPlay={move} onChange={(change) => show(change(line))}
              />
            )}
            <div className="rev-wide">{steps}</div>
            {!line.fen && here.length <= IN_BOOK && book && book.moves.length > 0 && (
              <BookMoves
                moves={book.moves} ready={book.key === key} start={{ move: game.moveNumber(), black: game.turn() === 'b' }} onPlay={move}
              />
            )}
            {!line.fen && (
              <Link
                className="analyse-explorer"
                to={`/learn/explorer${moves.length ? `?moves=${moves.join(',')}&at=${line.at}` : ''}`}
              >
                Open in the explorer
              </Link>
            )}
          </section>
          <section className="analyse-tools" aria-label="What to do with this position">
            {!game.isGameOver() && here.length > 0 && (line.fen ? (
              <p className="muted">You can play on against a bot from a game that began at the usual start, not from a set-up position.</p>
            ) : (
              <div className="analyse-play">
                <span>Play on from here as</span>
                {(['white', 'black'] as const).map((as) => (
                  <Button
                    key={as} size="small" icon="pawn"
                    onClick={() => playFrom({ moves: here, side: as, name: 'position on your analysis board', back: address })}
                  >
                    {as === 'white' ? 'White' : 'Black'}
                  </Button>
                ))}
              </div>
            ))}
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
              {moves.length > 0 && (
                <>
                  <Button
                    size="small" variant="quiet" icon={told?.about === 'game' && told.ok ? 'check' : 'save'} onClick={() => void copy('game')}
                    title="The moves as text (PGN), for other chess programs"
                  >
                    {copyLabel('game')}
                  </Button>
                  <Button
                    size="small" variant="quiet" icon="download" title="The moves as a PGN file"
                    onClick={() => downloadText('analysis.pgn', pgn(), 'application/x-chess-pgn')}
                  >
                    Download
                  </Button>
                </>
              )}
              {line.at > 0 && line.at < moves.length && (
                <Button size="small" variant="quiet" icon="trash" onClick={() => show(cut(line))} title="Your browser’s Back button brings them back">
                  Delete the moves after this one
                </Button>
              )}
              {(moves.length > 0 || line.fen) && <Button size="small" variant="quiet" icon="refresh" onClick={() => show(EMPTY)}>Start again</Button>}
            </div>
            <Saved address={address} suggested={opening?.name ?? (line.fen ? 'Set-up position' : 'Analysis')} empty={moves.length === 0 && !line.fen} />
          </section>
        </>
      )}
    </BoardStage>
  )
}

/** The line that isn't being looked at, its moves to click, and what to do about there being two. */
function OtherLine({ line, start, onGo, onPlay, onChange }: {
  line: Line
  start: { move: number; black: boolean }
  onGo: (to: (l: Line) => Line) => void
  onPlay: (uci: string) => void
  /** A change that takes moves away or swaps the lines. */
  onChange: (change: (l: Line) => Line) => void
}) {
  const other = otherLine(line)
  const from = line.side!.from
  const numberAt = (ply: number) => {
    const whole = ply + (start.black ? 1 : 0)
    return { move: start.move + Math.floor(whole / 2), black: whole % 2 === 1 }
  }
  const named = (all: string[]) => withNumbers(sans(all, line.fen).slice(from), numberAt(from))
  const labels = other ? named([...line.main.slice(0, from), ...other.moves]) : []
  const next = movesOf(line)[from]
  return (
    <div className="analyse-aside">
      <span>{line.aside ? 'You’re trying another line. The first one went:' : 'You tried another line here:'}</span>
      {other && (
        <div className="analyse-other">
          {labels.map((label, i) => <button key={i} type="button" onClick={() => onGo((l) => across(l, i + 1))}>{label}</button>)}
        </div>
      )}
      {other && next && line.at === from && (
        <div className="analyse-buttons">
          <span>From here</span>
          <Button size="small" onClick={() => onPlay(next)}>{named(movesOf(line).slice(0, from + 1))[0]}</Button>
          <Button size="small" onClick={() => onPlay(other.moves[0])}>{labels[0]}</Button>
        </div>
      )}
      <div className="analyse-buttons">
        {line.aside && <Button size="small" icon="back" onClick={() => onGo(rejoin)}>Back to the first line</Button>}
        {line.aside && <Button size="small" variant="quiet" onClick={() => onChange(promote)}>Make this the first line</Button>}
        <Button size="small" variant="quiet" icon="trash" title="Your browser’s Back button brings it back" onClick={() => onChange(drop)}>
          {line.aside ? 'Delete this line' : 'Delete it'}
        </Button>
      </div>
    </div>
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
