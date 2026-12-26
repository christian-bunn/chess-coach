import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type CoachConfig, type Level } from './api'
import type { Side } from './board/game'
import { usePuzzles } from './features/mistakes/usePuzzles'
import { useCoachGame, type Assistance } from './features/play/useCoachGame'
import { canSpeak, setServerVoice } from './features/play/voice'
import { navigate, useRoute } from './router'

/** A game to start from a position: the end of a course line, an opening, a puzzle. */
export interface PlayFromRequest {
  moves: string[]
  side: Side
  /** What it's from: "Italian Game". */
  name: string
  /** The page to go back to if they change their mind. */
  back: string
}

interface AppState {
  levels: Level[]
  /** Why the backend can't be reached, or null. */
  offline: string | null
  reconnect: () => void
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
  // The game's clock only runs while it's on screen.
  const coach = useCoachGame(mistakes.refresh, parts[0] !== 'play')
  const [levels, setLevels] = useState<Level[]>([])
  const [config, setConfig] = useState<CoachConfig>({ voice: false })
  const [offline, setOffline] = useState<string | null>(null)
  const [pending, setPending] = useState<PlayFromRequest | null>(null)

  const connect = () => {
    api.levels().then(
      (found) => {
        setLevels(found)
        setOffline(null)
      },
      (e: Error) => setOffline(e.message),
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

  return (
    <Context.Provider
      value={{
        levels,
        offline,
        reconnect: connect,
        voiceAvailable: config.voice || canSpeak(),
        coach,
        mistakes,
        pending,
        playFrom: (request) => {
          setPending(request)
          navigate('/play/from')
        },
        startPending: (level, assistance) => {
          if (!pending) return
          coach.actions.playOnFrom(
            pending.moves, pending.side, level, assistance,
            `Playing on from the ${pending.name} against ${level.name} (about ${level.elo}).`,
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
