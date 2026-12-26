import { Chess } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type OpeningLine, type OpeningPosition, type PracticeStep, type Repertoire, type RepertoireEntry } from '../../api'
import { gameFrom, numbered, sans, squaresOf } from '../../board/game'
import { useEngine } from '../analyse/useEngine'

export type OpeningSide = 'white' | 'black'

/**
 * checking: asking the backend what comes next
 * thinking: the student's move
 * opponent: the other side's book move is being played
 * wrong:    the student's move wasn't one of this opening's book moves (they try again)
 * done:     the opening's lines end here
 * error:    the backend couldn't be reached
 */
export type PracticeStatus = 'checking' | 'thinking' | 'opponent' | 'wrong' | 'done' | 'error'

export interface OpeningPractice {
  /** The opening being practised (UCI, from the start). */
  target: string[]
  side: OpeningSide
  /** What it's called. */
  opening: Named
  /** The repertoire entry this run reviews, if the opening is in the repertoire for this side. */
  entryId: string | null
  /** Once the run is complete and recorded: the entry as rescheduled, and whether the run counted (it was due). */
  review: { entry: RepertoireEntry; counted: boolean } | null
  /** Why the completed run couldn't be recorded, if it couldn't. */
  unsaved: string | null
  moves: string[]
  status: PracticeStatus
  /** The book moves the student can play now, most lines first (shown on request). */
  options: PracticeStep['moves']
  shown: boolean
  /** Positions where the student's first try wasn't a book move, or they asked to be shown it. */
  mistakes: number
  /** The student's last try that wasn't a book move, in SAN. */
  wrong: string | null
}

export type Named = Pick<OpeningLine, 'name' | 'eco'>

/** What the board shows on the Openings page. */
export interface OpeningBoard {
  game: Chess
  interactive: boolean
  userColor: 'w' | 'b'
  orientation: OpeningSide
  lastMove: { from: string; to: string } | null
  /** A book move being pointed at in the list, or the answer when practising. */
  arrow: { from: string; to: string } | null
}

/** Who chooses an opening: whoever plays its last move (1.e4 c5, the Sicilian, is Black's choice). */
export function sideOf(line: OpeningLine): OpeningSide {
  return line.moves.length % 2 === 1 || line.moves.length === 0 ? 'white' : 'black'
}

/** No opening in particular: the board from the start, for finding one by its moves. */
export const FROM_THE_START: OpeningLine = { name: 'From the first move', eco: '', moves: [], pgn: '' }

const sideToMove = (moves: string[]): OpeningSide => (moves.length % 2 === 0 ? 'white' : 'black')
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** One of the book moves at random, the more lines through it the likelier, so main lines come up most. */
function pick(moves: PracticeStep['moves']): string {
  let roll = Math.random() * moves.reduce((sum, m) => sum + m.lines, 0)
  for (const m of moves) {
    roll -= m.lines
    if (roll < 0) return m.uci
  }
  return moves[0].uci
}

/** Exploring, as it can be left and come back to. */
export interface Place {
  line: OpeningLine
  path: string[]
  at: number
  side: OpeningSide
}

/** The Openings page: choosing an opening, exploring its book moves, and practising it from memory. */
export function useOpenings() {
  const [featured, setFeatured] = useState<{ group: string; side: OpeningSide; lines: OpeningLine[] }[] | null>(null)
  const [listFailed, setListFailed] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<OpeningLine[] | null>(null)
  const [searchFailed, setSearchFailed] = useState<string | null>(null)
  const [line, setLine] = useState<OpeningLine | null>(null)
  // The side the student is looking at it as: the board faces it, and it's whose games are counted.
  const [side, setSide] = useState<OpeningSide>('white')
  // Exploring: the moves on the path, and how many of them are on the board (stepping back keeps the rest).
  const [path, setPath] = useState<string[]>([])
  const [at, setAt] = useState(0)
  const [hover, setHover] = useState<string | null>(null)
  // Only a move that's really played glides and makes a sound. Stepping through moves is instant and silent.
  const [glide, setGlide] = useState(false)
  const [practice, setPractice] = useState<OpeningPractice | null>(null)
  // Looking back while practising: how many of `moves` are on the board. It belongs to those moves, so as soon as
  // another is played the board is back at the live position.
  const [look, setLook] = useState<{ moves: string[]; at: number } | null>(null)
  const [repertoire, setRepertoire] = useState<Repertoire | null>(null)
  const [repertoireFailed, setRepertoireFailed] = useState<string | null>(null)
  // Bumped when a practice run starts or stops, so a stopped run's late replies are dropped.
  const run = useRef(0)
  const startedAt = useRef(0)

  const refreshRepertoire = () => {
    api.repertoire.list().then(setRepertoire, () => {})
  }
  const loadLists = () => {
    setListFailed(null)
    Promise.all([api.openings.featured().then(setFeatured), api.repertoire.list().then(setRepertoire)]).catch((e: Error) =>
      setListFailed(e.message),
    )
  }
  useEffect(loadLists, [])

  /** The repertoire entry for an opening line played as `side`, if there is one. */
  const entryFor = (moves: string[], side: OpeningSide) =>
    repertoire?.entries.find((e) => e.side === side && e.moves.join(' ') === moves.join(' ')) ?? null

  /** Save a change to the repertoire, and show it. */
  const change = async (saving: Promise<unknown>) => {
    setRepertoireFailed(null)
    try {
      await saving
    } catch (e) {
      setRepertoireFailed((e as Error).message)
    }
    refreshRepertoire()
  }
  const addToRepertoire = (as: OpeningSide, moves: string[], { name, eco }: Named) =>
    change(api.repertoire.add({ name, eco, moves, side: as }))
  const removeFromRepertoire = (id: string) => change(api.repertoire.remove(id))

  // Search as you type.
  const [searches, setSearches] = useState(0)
  useEffect(() => {
    setSearchFailed(null)
    if (!query.trim()) {
      setResults(null)
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(
      () =>
        api.openings.search(query, controller.signal).then(setResults, (e: Error) => {
          if (!controller.signal.aborted) setSearchFailed(e.message)
        }),
      200,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [query, searches])

  const current = useMemo(() => path.slice(0, at), [path, at])
  const practising = practice !== null
  const exploring = line !== null && !practising

  // While exploring: what the position is and its book moves. They never change, so going back to one is instant.
  const key = current.join(',')
  const known = useRef(new Map<string, OpeningPosition>())
  const [, arrived] = useState(0)
  const [positionFailed, setPositionFailed] = useState<{ key: string; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!exploring || known.current.has(key)) return
    const controller = new AbortController()
    api.openings.explore(current, controller.signal).then(
      (found) => {
        known.current.set(key, found)
        arrived((n) => n + 1)
      },
      (e: Error) => {
        if (!controller.signal.aborted) setPositionFailed({ key, error: e.message })
      },
    )
    return () => controller.abort()
  }, [exploring, key, tries])
  const position = known.current.get(key) ?? null
  // It waits a moment before asking, so stepping quickly doesn't have the engine look at every position on the way.
  // Only while there's an opening on the board: the list of openings has no position to weigh.
  const engine = useEngine(current, undefined, line !== null)
  /** What the moves on the board are called: the last named opening along them. */
  const here: Named = position?.opening ?? { name: line?.name ?? '', eco: line?.eco ?? '' }

  /** Put an opening on the board, or go back to where one was left. */
  const open = (place: Place) => {
    run.current++
    setLine(place.line)
    setPath(place.path)
    setAt(Math.max(0, Math.min(place.path.length, place.at)))
    setSide(place.side)
    setPractice(null)
    setHover(null)
    setGlide(false)
    setRepertoireFailed(null)
  }
  const choose = (next: OpeningLine) => open({ line: next, path: next.moves, at: next.moves.length, side: sideOf(next) })

  /** Open a line of moves that came without a name (from an address), and find out what it's called. */
  const openMoves = (moves: string[], at: number) => {
    if (moves.length === 0) {
      choose(FROM_THE_START)
      return
    }
    const opened: OpeningLine = { name: 'Your line', eco: '', moves, pgn: numbered(sans(moves)) }
    open({ line: opened, path: moves, at, side: sideOf(opened) })
    api.openings.explore(moves).then(
      ({ opening }) => opening && setLine((l) => (l === opened ? { ...l, ...opening } : l)),
      () => {}, // it goes without a name; the position itself says what went wrong
    )
  }

  const close = () => {
    run.current++
    setLine(null)
    setPractice(null)
    setPath([])
    setAt(0)
    setSide('white')
    setHover(null)
    setGlide(false)
  }

  const step = (to: number) => {
    setHover(null)
    setGlide(false)
    setAt(Math.max(0, Math.min(path.length, to)))
  }

  /** Play a move while exploring (a book move or not). If it's the next move on the path, keep the rest. Before an
   * opening is chosen, a move on the board starts one. */
  const explore = (uci: string) => {
    if (!line) setLine(FROM_THE_START)
    setHover(null)
    setGlide(true)
    if (path[at] !== uci) setPath([...path.slice(0, at), uci])
    setAt(at + 1)
  }

  type Run = Pick<OpeningPractice, 'target' | 'side' | 'opening' | 'entryId'>

  /** A completed run reviews the opening (if it was due), which sets when it comes back. */
  const record = async (id: number, entryId: string, mistakes: number, seconds: number) => {
    let review: OpeningPractice['review'] = null
    let unsaved: string | null = null
    try {
      review = await api.repertoire.review(entryId, mistakes, seconds)
    } catch (e) {
      unsaved = (e as Error).message
    }
    if (id === run.current) setPractice((p) => p && { ...p, review, unsaved })
    refreshRepertoire()
  }
  const taken = useRef(0) // seconds the completed run took, in case it has to be recorded again
  const recordAgain = () => {
    if (practice?.entryId) void record(run.current, practice.entryId, practice.mistakes, taken.current)
  }

  const advance = async (id: number, of: Run, moves: string[], mistakes: number) => {
    let next: PracticeStep
    try {
      next = await api.openings.practice(of.target, moves)
    } catch {
      if (id === run.current) setPractice((p) => p && { ...p, status: 'error' })
      return
    }
    if (id !== run.current) return
    const { target, side, opening, entryId } = of
    const base = { target, side, opening, entryId, review: null, unsaved: null, moves, shown: false, mistakes, wrong: null }
    if (!next.on_line || next.moves.length === 0) {
      setPractice({ ...base, status: 'done', options: [] })
      if (entryId) {
        taken.current = Math.min(3600, Math.round((Date.now() - startedAt.current) / 1000))
        void record(id, entryId, mistakes, taken.current)
      }
    } else if (sideToMove(moves) === side) {
      setPractice({ ...base, status: 'thinking', options: next.moves })
    } else {
      // The opponent plays one of its book moves, after a moment so it can be followed.
      setPractice({ ...base, status: 'opponent', options: [] })
      await wait(450)
      if (id !== run.current) return
      const played = [...moves, pick(next.moves)]
      setGlide(true)
      setPractice({ ...base, moves: played, status: 'checking', options: [] })
      void advance(id, of, played, mistakes)
    }
  }

  /** Practise an opening from the start (the line on the board by default), playing `as`. */
  const startPractice = (as: OpeningSide, target: string[] = current, opening: Named = here) => {
    const id = ++run.current
    startedAt.current = Date.now()
    const of: Run = { target, side: as, opening, entryId: entryFor(target, as)?.id ?? null }
    setHover(null)
    setGlide(false)
    setPractice({
      ...of, review: null, unsaved: null, moves: [], status: 'checking', options: [], shown: false, mistakes: 0, wrong: null,
    })
    void advance(id, of, [], 0)
  }

  /** Go on with a run that stopped because the backend couldn't be reached. */
  const resumePractice = () => {
    if (!practice) return
    setPractice({ ...practice, status: 'checking' })
    void advance(run.current, practice, practice.moves, practice.mistakes)
  }

  /** Open an opening from the repertoire and practise it as its side. */
  const practiseEntry = (entry: RepertoireEntry) => {
    const { name, eco, moves, side: as } = entry
    open({ line: { name, eco, moves, pgn: numbered(sans(moves)) }, path: moves, at: moves.length, side: as })
    startPractice(as, moves, { name, eco })
  }

  /** The next opening due for review (not the one just practised), if any. */
  const nextDue = (): RepertoireEntry | null => {
    const now = Date.now()
    return repertoire?.entries.find((e) => new Date(e.due).getTime() <= now && e.id !== practice?.entryId) ?? null
  }

  const practiceMove = (uci: string) => {
    const p = practice
    if (!p || (p.status !== 'thinking' && p.status !== 'wrong')) return
    if (p.options.some((o) => o.uci === uci)) {
      const played = [...p.moves, uci]
      setGlide(true)
      setPractice({ ...p, moves: played, status: 'checking', wrong: null, shown: false })
      void advance(run.current, p, played, p.mistakes)
      return
    }
    const san = gameFrom(p.moves).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san
    // A position counts once as a mistake, however many tries it takes, and whether or not they were shown the move.
    setPractice({ ...p, status: 'wrong', wrong: san, mistakes: p.status === 'wrong' || p.shown ? p.mistakes : p.mistakes + 1 })
  }

  // Being shown the move counts as a mistake (unless a wrong try here already did): it wasn't recalled. It's drawn on
  // the live position, so that's where the board goes.
  const showAnswer = () => {
    lookAt(Infinity)
    setPractice((p) => p && { ...p, shown: true, mistakes: p.status === 'wrong' || p.shown ? p.mistakes : p.mistakes + 1 })
  }

  const stopPractice = () => {
    run.current++
    setGlide(false)
    setPractice(null)
  }

  /**
   * Leave practice to go over the line just played: the board goes to where the opening's variations begin, with
   * the rest of the line ahead, so stepping forward shows the other book moves at each point. (Where a run ends,
   * no named line goes on, so there's nothing left to explore there.)
   */
  const goOverPractice = () => {
    if (!practice) return
    const { moves, target } = practice
    stopPractice()
    setPath(moves)
    setAt(Math.min(target.length, moves.length))
  }

  // How many of the run's moves are on the board, if it isn't all of them.
  const looking = practice && look?.moves === practice.moves && look.at < practice.moves.length ? look.at : null
  const lookAt = (to: number) => {
    if (!practice) return
    setGlide(false)
    setLook(to >= practice.moves.length ? null : { moves: practice.moves, at: Math.max(0, to) })
  }

  /** The line of moves the board can step through: the run being practised, or the one being explored. */
  const steps = practice
    ? { at: looking ?? practice.moves.length, of: practice.moves.length, go: lookAt }
    : { at, of: path.length, go: step }

  const board = useMemo((): OpeningBoard => {
    if (practice) {
      const shown = practice.moves.slice(0, looking ?? practice.moves.length)
      const last = shown.at(-1)
      const answer = practice.shown && looking === null ? practice.options[0]?.uci : undefined
      return {
        game: gameFrom(shown),
        interactive: looking === null && (practice.status === 'thinking' || practice.status === 'wrong'),
        userColor: practice.side === 'white' ? 'w' : 'b',
        orientation: practice.side,
        lastMove: last ? squaresOf(last) : null,
        arrow: answer ? squaresOf(answer) : null,
      }
    }
    const game = gameFrom(current)
    const last = current.at(-1)
    return {
      game,
      interactive: true,
      userColor: game.turn(),
      orientation: side,
      lastMove: last ? squaresOf(last) : null,
      arrow: hover ? squaresOf(hover) : null,
    }
  }, [practice, looking, current, hover, side])

  return {
    featured, listFailed, loadLists, query, setQuery, results, searchFailed, searchAgain: () => setSearches((n) => n + 1),
    line, choose, open, openMoves, close, side, setSide,
    path, at, current, here, step, explore, setHover,
    position, positionFailed: positionFailed?.key === key ? positionFailed.error : null,
    positionAgain: () => {
      setPositionFailed(null)
      setTries((n) => n + 1)
    },
    evaluation: (engine.analysis ?? engine.before)?.eval ?? null,
    practice, looking, startPractice, resumePractice, practiceMove, showAnswer, stopPractice, goOverPractice, recordAgain,
    repertoire, repertoireFailed, entryFor, addToRepertoire, removeFromRepertoire, practiseEntry, nextDue,
    board, glide, steps,
  }
}
