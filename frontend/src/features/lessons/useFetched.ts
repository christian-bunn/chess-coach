import { useCallback, useEffect, useState } from 'react'

/** Something from the server, loaded when `key` changes, with a way to ask again. */
export function useFetched<T>(load: () => Promise<T>, key: string) {
  const [value, setValue] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    let current = true
    setError(null)
    load().then((v) => current && setValue(v), (e: Error) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [key, turn])
  return { value, error, again: useCallback(() => setTurn((t) => t + 1), []) }
}
