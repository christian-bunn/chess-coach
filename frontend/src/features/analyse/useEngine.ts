import { useEffect, useRef, useState } from 'react'
import { api, type Analysis } from '../../api'

/** The engine's look at the position after `moves`. While a new one is on its way, `analysis` is null and `before`
 * is the last one, so what it's shown in can hold still. */
export function useEngine(moves: string[], fen?: string) {
  const key = `${fen ?? ''}|${moves.join(',')}`
  const known = useRef(new Map<string, Analysis>())
  const [, arrived] = useState(0)
  const [failed, setFailed] = useState<{ key: string; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  const before = useRef<Analysis | null>(null)

  useEffect(() => {
    if (known.current.has(key)) return
    const controller = new AbortController()
    // A moment's wait, so holding an arrow key down doesn't ask about every position on the way.
    const timer = setTimeout(() => {
      api.analyze(moves, controller.signal, fen).then(
        (found) => {
          known.current.set(key, found)
          setFailed(null)
          arrived((n) => n + 1)
        },
        (e: Error) => {
          if (!controller.signal.aborted) setFailed({ key, error: e.message })
        },
      )
    }, 140)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [key, tries])

  const analysis = known.current.get(key) ?? null
  if (analysis) before.current = analysis
  return {
    analysis,
    before: before.current,
    error: failed?.key === key ? failed.error : null,
    retry: () => {
      setFailed(null)
      setTries((n) => n + 1)
    },
  }
}
