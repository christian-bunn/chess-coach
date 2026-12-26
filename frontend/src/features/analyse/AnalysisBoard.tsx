import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type OpeningPosition } from '../../api'
import { BEST_ARROW } from '../../board/arrows'
import type { BoardProps } from '../../board/Board'
import { BoardStage } from '../../board/BoardStage'
import { sans, squaresOf, type Side } from '../../board/game'
import { Moves, StepButtons } from '../../review/Moves'
import '../../review/review.css'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button } from '../../ui'
import { isTyping } from '../../ui/keys'
import { AnalyseTabs } from './AnalyseTabs'
import { EngineLines } from './EngineLines'
import { EMPTY, boardOf, fromQuery, movesOf, play, played, promote, rejoin, step, toQuery, type Line } from './line'
import { Palette, SetUp } from './SetUp'
import { useEditor } from './useEditor'
import { useEngine } from './useEngine'

/** What was on the board last, so a look at another page doesn't clear it. */
let last: { line: Line; side: Side } | null = null

const ENGINE_KEY = 'chess-coach.analyse-engine'
const engineWanted = () => {
  try {
    return localStorage.getItem(ENGINE_KEY) !== 'off'
  } catch {
    return true
  }
}

/** The analysis board: move for both sides, go back and try something else, and see what the engine thinks. */
export function AnalysisBoard() {
  const { query } = useRoute()
  const { playFrom } = useApp()
  const asked = (): { line: Line; side: Side } => ({ line: fromQuery(query), side: query.get('side') === 'black' ? 'black' : 'white' })
  const [{ line, side }, setBoard] = useState(() => (query.size === 0 && last ? last : asked()))
  const setLine = (change: (l: Line) => Line) => setBoard((b) => ({ ...b, line: change(b.line) }))
  const [glide, setGlide] = useState(false)
  const [engineOn, setEngineOn] = useState(engineWanted)
  const [settingUp, setSettingUp] = useState<'pieces' | 'paste' | 'opening' | null>(null)
  const editor = useEditor()
  const [copied, setCopied] = useState(false)

  // The address follows the board, so a reload or a bookmark brings it back; and a new address changes the board.
  const written = useRef<string | null>(null)
  useEffect(() => {
    last = { line, side }
    const timer = setTimeout(() => {
      written.current = `/analyse${toQuery(line, side)}`
      navigate(written.current, { replace: true })
    }, 250)
    return () => clearTimeout(timer)
  }, [line, side])
  useEffect(() => {
    if (query.size === 0 || window.location.hash === `#${written.current}`) return
    setBoard(asked())
    setSettingUp(null)
  }, [query])

  const moves = movesOf(line)
  const here = played(line)
  const game = useMemo(() => boardOf(line), [line])
  const engine = useEngine(here, line.fen)
  const best = engineOn && !settingUp ? engine.analysis?.lines[0] : undefined
  const list = useMemo(() => sans(moves, line.fen).map((san) => ({ san, grade: null })), [moves.join(), line.fen])

  // The opening it's in, if it started from the beginning.
  const [opening, setOpening] = useState<OpeningPosition['opening']>(null)
  const early = here.slice(0, 30).join(',')
  useEffect(() => {
    if (line.fen || !early) {
      setOpening(null)
      return
    }
    const controller = new AbortController()
    api.openings.explore(early.split(','), controller.signal).then((found) => setOpening(found.opening), () => {})
    return () => controller.abort()
  }, [early, line.fen])

  const goTo = (at: number) => {
    setGlide(false)
    setLine((l) => step(l, at))
  }
  const move = (uci: string) => {
    setGlide(true)
    setLine((l) => play(l, uci))
  }
  const show = (next: Line) => {
    setGlide(false)
    setBoard((b) => ({ ...b, line: next }))
    setSettingUp(null)
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || settingUp) return
      if (e.key === 'ArrowLeft') goTo(line.at - 1)
      else if (e.key === 'ArrowRight') goTo(line.at + 1)
      else if (e.key === 'Home') goTo(0)
      else if (e.key === 'End') goTo(moves.length)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  const setUp = () => {
    editor.open(game.fen())
    setSettingUp('pieces')
  }
  const copy = () => {
    navigator.clipboard.writeText(game.fen()).then(
      () => {
        setCopied(true)
        setTimeout(() => setCopied(false), 2000)
      },
      () => {},
    )
  }

  const lastMove = here.at(-1)
  const board: BoardProps =
    settingUp === 'pieces'
      ? {
          game: editor.game(), orientation: side, interactive: false, userColor: 'both', lastMove: null, badge: null, arrows: [],
          onMove: () => {}, onSquare: editor.put, animate: false,
        }
      : {
          game, orientation: side, interactive: true, userColor: 'both', lastMove: lastMove ? squaresOf(lastMove) : null, badge: null,
          arrows: best ? [{ startSquare: best.uci.slice(0, 2), endSquare: best.uci.slice(2, 4), color: BEST_ARROW }] : [],
          onMove: move, animate: glide,
        }
  const start = line.fen ? { move: Number(line.fen.split(' ')[5]) || 1, black: line.fen.split(' ')[1] === 'b' } : undefined
  const steps = <StepButtons at={line.at} of={moves.length} onStep={goTo} />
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
            game={game} engine={engine} shown={engineOn} onPlay={move}
            onShow={(shown) => {
              setEngineOn(shown)
              try {
                localStorage.setItem(ENGINE_KEY, shown ? 'on' : 'off')
              } catch {
                // not remembered; fine
              }
            }}
          />
          <section className="analyse-moves" aria-label="Moves">
            {opening && <p className="opening-name">{opening.name}</p>}
            {moves.length === 0 ? (
              <p className="muted">Move the pieces for both sides, or set up a position to look at.</p>
            ) : (
              <Moves plies={list} current={line.at} onSelect={goTo} start={start} />
            )}
            {line.side && (
              <div className="analyse-aside">
                <span>
                  {line.aside ? 'You’re trying another line.' : 'You tried another line here.'}
                </span>
                {line.aside ? (
                  <>
                    <Button size="small" icon="back" onClick={() => setLine(rejoin)}>Back to the first line</Button>
                    <Button size="small" variant="quiet" onClick={() => setLine(promote)}>Keep this one instead</Button>
                  </>
                ) : (
                  <Button size="small" onClick={() => setLine((l) => ({ ...l, aside: true, at: l.side!.from + l.side!.moves.length }))}>See it again</Button>
                )}
              </div>
            )}
            <div className="rev-wide">{steps}</div>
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
                    onClick={() => playFrom({ moves: here, side: as, name: 'position on your analysis board', back: `/analyse${toQuery(line, side)}` })}
                  >
                    {as === 'white' ? 'White' : 'Black'}
                  </Button>
                ))}
              </div>
            ))}
            <div className="analyse-buttons">
              <Button size="small" icon="layers" onClick={setUp}>Set up a position</Button>
              <Button size="small" icon="book" onClick={() => setSettingUp('opening')}>Find an opening</Button>
              <Button size="small" variant="quiet" icon={copied ? 'check' : 'save'} onClick={copy} title="The position as one line of text, for other chess programs">
                {copied ? 'Copied' : 'Copy the position'}
              </Button>
              {(moves.length > 0 || line.fen) && <Button size="small" variant="quiet" icon="refresh" onClick={() => show(EMPTY)}>Start again</Button>}
            </div>
          </section>
        </>
      )}
    </BoardStage>
  )
}
