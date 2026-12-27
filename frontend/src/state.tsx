import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { UNREACHABLE, api, type CoachConfig, type Level } from './api'
import type { Side } from './board/game'
import { usePuzzles } from './features/mistakes/usePuzzles'
import { isNormalStart, readPosition } from './features/play/position'
import { useCoachGame, type Assistance } from './features/play/useCoachGame'
import { canSpeak, setServerVoice } from './features/play/voice'
import { navigate, useRoute } from './router'

/** A game to start from a position: the end of a course line, an opening, a puzzle. */
export interface PlayFromRequest {
  moves: string[]
  /** The position the moves start from (FEN), if it isn't the normal starting one. There may then be no moves at all.
   * Either side may be to move: if it's the bot's turn, the bot begins. */
  fen?: string | null
  side: Side
  /** What it's from: "Italian Game". */
  name: string
  /** The page to go back to if they change their mind. */
  back: string
  /** Ask for the bot to open the way the student's real opponents did (the switch on the page can still turn it off). */
  faced?: boolean
}

interface AppState {
  levels: Level[]
  /** Nothing is answering: the coach isn't running, or is still starting. It's asked again until it does. */
  offline: boolean
  /** Goes up each time the coach comes back: something to ask again on. */
  connection: number
  voiceAvailable: boolean
  /** The game in Play. It's kept here so it's still there after a look at another page. */
  coach: ReturnType<typeof useCoachGame>
  /** Puzzles from the student's own mistakes; games add to them. */
  mistakes: ReturnType<typeof usePuzzles>
  /** Play a game from a position: goes to Play, where the opponent is chosen first. */
  playFrom: (request: PlayFromRequest) => void
  pending: PlayFromRequest | null
  startPending: (level: Level, assistance: Assistance) => void
  cancelPending: () => void
}

const Context = createContext<AppState | null>(null)

export function useApp(): AppState {
  const state = useContext(Context)
  if (!state) throw new Error('useApp outside AppProvider')
  return state
}

export function AppProvider({ children }: { children: ReactNode }) {
  const { parts } = useRoute()
  const mistakes = usePuzzles()
  const [pending, setPending] = useState<PlayFromRequest | null>(null)
  // The game's clock only runs while it's on screen, which it isn't behind the page for choosing the next one.
  const coach = useCoachGame(mistakes.refresh, parts[0] !== 'play' || parts[1] === 'new' || (parts[1] === 'from' && pending !== null))
  const [levels, setLevels] = useState<Level[]>([])
  const [config, setConfig] = useState<CoachConfig>({ voice: false })
  const [offline, setOffline] = useState(false)
  const [connection, setConnection] = useState(0)

  const connect = () => {
    api.levels().then(
      (found) => {
        setLevels(found)
        setOffline(false)
      },
      () => setOffline(true),
    )
    api.config().then(
      (c) => {
        setServerVoice(c.voice)
        setConfig(c)
      },
      () => {}, // without it, the built-in comments are used
    )
  }
  useEffect(connect, [])
  useEffect(() => {
    const lost = () => setOffline(true)
    window.addEventListener(UNREACHABLE, lost)
    return () => window.removeEventListener(UNREACHABLE, lost)
  }, [])
  useEffect(() => {
    if (!offline) return
    const timer = window.setInterval(connect, 2000)
    return () => {
      window.clearInterval(timer)
      setConnection((n) => n + 1)
      mistakes.refresh()
    }
  }, [offline])

  return (
    <Context.Provider
      value={{
        levels,
        offline,
        connection,
        voiceAvailable: config.voice || canSpeak(),
        coach,
        mistakes,
        pending,
        playFrom: (request) => {
          // Tidied, as a pasted one is. One that can't be read is left for the setup page to say so.
          const read = request.fen ? readPosition(request.fen) : null
          const fen = read && 'fen' in read ? read.fen : request.fen
          setPending({ ...request, fen: fen && !isNormalStart(fen) ? fen : null })
          navigate(request.faced ? '/play/from?faced=1' : '/play/from')
        },
        startPending: (level, assistance) => {
          if (!pending) return
          coach.actions.playOnFrom(
            pending.moves, pending.side, level, assistance,
            `Playing on from the ${pending.name} against ${level.name} (about ${level.elo}).`, pending.fen,
          )
          setPending(null)
          navigate('/play', { replace: true })
        },
        cancelPending: () => {
          navigate(pending?.back ?? '/play', { replace: true })
          setPending(null)
        },
      }}
    >
      {children}
    </Context.Provider>
  )
}
