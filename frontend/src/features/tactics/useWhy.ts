import { useEffect, useState } from 'react'
import type { Walk } from '../../board/walk'
import { tactics } from './api'

/**
 * Why a puzzle's solution works. It's asked for as soon as the puzzle is on the board, because the engine needs a few
 * seconds, and that way it's ready when the puzzle is solved. undefined: not here yet. null: it couldn't be had.
 */
export function useWhy(id: string): Walk | null | undefined {
  const [found, setFound] = useState<{ id: string; walk: Walk | null } | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    tactics.why(id, controller.signal).then(
      (walk) => setFound({ id, walk }),
      () => {
        if (!controller.signal.aborted) setFound({ id, walk: null })
      },
    )
    return () => controller.abort()
  }, [id])
  return found?.id === id ? found.walk : undefined
}
