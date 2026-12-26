import { useCallback, useEffect, useRef, useState } from 'react'
import { games, type Queue } from './api'

/** The background analysis, kept up to date while it has something to do. `onFinished` is called when another game
 * has been done. */
export function useQueue(onFinished?: () => void) {
  const [queue, setQueue] = useState<Queue | null>(null)
  const latest = useRef(onFinished)
  latest.current = onFinished
  const waiting = useRef<number | null>(null)

  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  // Answers can come out of order: one that was asked for before the one on show is out of date.
  const asked = useRef(0)
  const shown = useRef(0)

  const take = useCallback((q: Queue, turn: number) => {
    if (turn < shown.current) return
    shown.current = turn
    if (waiting.current !== null && q.waiting < waiting.current) latest.current?.()
    waiting.current = q.waiting
    setQueue(q)
  }, [])
  const refresh = useCallback(() => {
    const turn = ++asked.current
    return games.queue().then((q) => take(q, turn), () => {})
  }, [take])
  /** Never rejects: what went wrong is in `failed`, with a way to try again. */
  const change = useCallback(
    (what: Parameters<typeof games.changeQueue>[0]): Promise<void> => {
      const turn = ++asked.current
      setFailed(null)
      return games.changeQueue(what).then(
        (q) => take(q, turn),
        (e: Error) => setFailed({ error: e.message, retry: () => void change(what) }),
      )
    },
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

  return { queue, refresh, change, failed }
}

export type QueueState = ReturnType<typeof useQueue>
