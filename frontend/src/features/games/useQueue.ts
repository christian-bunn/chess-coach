import { useCallback, useEffect, useRef, useState } from 'react'
import { games, type Queue } from './api'

/** The background analysis, kept up to date while it has something to do. `onFinished` is called when another game
 * has been done. */
export function useQueue(onFinished?: () => void) {
  const [queue, setQueue] = useState<Queue | null>(null)
  const latest = useRef(onFinished)
  latest.current = onFinished
  const waiting = useRef<number | null>(null)

  const take = useCallback((q: Queue) => {
    if (waiting.current !== null && q.waiting < waiting.current) latest.current?.()
    waiting.current = q.waiting
    setQueue(q)
  }, [])
  const refresh = useCallback(() => games.queue().then(take, () => {}), [take])
  const change = useCallback(
    (what: Parameters<typeof games.changeQueue>[0]) => games.changeQueue(what).then(take),
    [take],
  )

  useEffect(() => {
    void refresh()
  }, [refresh])
  const busy = queue !== null && queue.waiting > 0 && queue.state !== 'paused'
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => document.visibilityState === 'visible' && void refresh(), 2000)
    return () => clearInterval(timer)
  }, [busy, refresh])

  return { queue, refresh, change }
}

export type QueueState = ReturnType<typeof useQueue>
