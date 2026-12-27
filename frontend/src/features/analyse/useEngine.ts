import { useEffect, useRef, useState } from 'react'
import { api, type Analysis } from '../../api'
import { fetchThreat, fetchWhyNot, lookDeeper, type Threat, type WhyNot } from './api'

const keyOf = (moves: string[], fen?: string) => `${fen ?? ''}|${moves.join(',')}`

/** The engine's look at the position after `moves`, while it's `on`. While a new one is on its way, `analysis` is null
 * and `before` is the last one, so what it's shown in can hold still. */
export function useEngine(moves: string[], fen: string | undefined, on: boolean) {
  const key = keyOf(moves, fen)
  const known = useRef(new Map<string, Analysis>())
  const deep = useRef(new Set<string>())
  const [, arrived] = useState(0)
  const [failed, setFailed] = useState<{ key: string; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  const before = useRef<Analysis | null>(null)

  useEffect(() => {
    if (!on || known.current.has(key)) return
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
  }, [key, tries, on])

  // The longer look at this position. Going anywhere else calls it off, which frees the engine for the next one.
  const [deepening, setDeepening] = useState<AbortController | null>(null)
  useEffect(() => () => deepening?.abort(), [deepening, key, on])
  const deeper = () => {
    const controller = new AbortController()
    setDeepening(controller)
    lookDeeper(moves, fen, controller.signal)
      .then(
        (found) => {
          known.current.set(key, found)
          deep.current.add(key)
        },
        (e: Error) => {
          if (!controller.signal.aborted) setFailed({ key, error: e.message })
        },
      )
      .finally(() => setDeepening((now) => (now === controller ? null : now)))
  }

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
    deeper,
    deepening: deepening !== null && !deepening.signal.aborted,
    /** Whether this is already the longer look. */
    isDeep: deep.current.has(key),
  }
}

/** What's threatened in the position after `moves`, while it's `on`: undefined until it's known, null for nothing. */
export function useThreat(moves: string[], fen: string | undefined, on: boolean) {
  const key = keyOf(moves, fen)
  const known = useRef(new Map<string, Threat | null>())
  const [, arrived] = useState(0)
  const [failed, setFailed] = useState<{ key: string; error: string } | null>(null)
  useEffect(() => {
    if (!on || known.current.has(key)) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setFailed(null)
      fetchThreat(moves, fen, controller.signal).then(
        (found) => {
          known.current.set(key, found)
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
  }, [key, on])
  return { threat: on ? known.current.get(key) : undefined, error: failed?.key === key ? failed.error : null }
}

/** Why not `move` (UCI) in the position after `moves`? Nothing is asked while it's null, and an answer is only ever
 * given for the question it belongs to. It doesn't matter whether the engine's own panel is shown: this was asked for. */
export function useWhyNot(moves: string[], fen: string | undefined, move: string | null) {
  const key = move && `${keyOf(moves, fen)}|${move}`
  const known = useRef(new Map<string, WhyNot>())
  const [, arrived] = useState(0)
  const [failed, setFailed] = useState<{ key: string; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!key || !move || known.current.has(key)) return
    const controller = new AbortController()
    setFailed(null)
    fetchWhyNot(moves, move, fen, controller.signal).then(
      (found) => {
        if (controller.signal.aborted) return
        known.current.set(key, found)
        arrived((n) => n + 1)
      },
      (e: Error) => {
        if (!controller.signal.aborted) setFailed({ key, error: e.message })
      },
    )
    return () => controller.abort()
  }, [key, tries])
  return {
    answer: key ? known.current.get(key) ?? null : null,
    error: key && failed?.key === key ? failed.error : null,
    retry: () => setTries((n) => n + 1),
  }
}
