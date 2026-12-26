import { useEffect, useRef } from 'react'
import { isTyping } from '../../ui/keys'

/** Enter and Space press the page's main button (unless the student is on another one); other keys do what's given. */
export function useKeys(primary: (() => void) | null, others: Record<string, () => void> = {}) {
  const latest = useRef({ primary, others })
  latest.current = { primary, others }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const { primary, others } = latest.current
      const enter = e.key === 'Enter' || e.key === ' '
      const go = enter ? primary : (others[e.key] ?? null)
      if (!go || (enter && (e.target as HTMLElement).closest('button, a, summary'))) return
      // Taken before the board sees it, which would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      go()
    }
    window.addEventListener('keydown', pressed, true)
    return () => window.removeEventListener('keydown', pressed, true)
  }, [])
}
