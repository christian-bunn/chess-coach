import { useEffect, useRef } from 'react'
import { isTyping } from '../../ui/keys'

/** Enter, and Space beside a board, do the one obvious thing while `on` is true; other keys can be given too. A key
 * pressed on a button or a link keeps its own meaning, and on a page that scrolls (`scrolls`) so does Space. */
export function useKeys(on: boolean, go: () => void, { others = {}, scrolls = false }: { others?: Record<string, () => void>; scrolls?: boolean } = {}) {
  const latest = useRef({ on, go, others, scrolls })
  latest.current = { on, go, others, scrolls }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const { on, go, others, scrolls } = latest.current
      const other = others[e.key]
      if (other) {
        e.preventDefault()
        other()
      } else if (on && (e.key === 'Enter' || (e.key === ' ' && !scrolls)) && !(e.target as HTMLElement).closest('button, a, summary')) {
        // Taken before the board sees it: a piece that was clicked last would be picked up by it.
        e.preventDefault()
        e.stopPropagation()
        go()
      }
    }
    window.addEventListener('keydown', pressed, true)
    return () => window.removeEventListener('keydown', pressed, true)
  }, [])
}
