import { useEffect, useRef } from 'react'
import { isTyping } from '../../ui/keys'

/** Enter and Space press the primary button, unless the student is on another one; the other keys given do what they
 * say (a letter is given in lower case, and works with Caps Lock on too). */
export function useKeys(primary: (() => void) | null, others: Record<string, () => void> = {}) {
  const latest = useRef({ primary, others })
  latest.current = { primary, others }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const { primary, others } = latest.current
      const pressing = e.key === 'Enter' || e.key === ' '
      const go = others[e.key] ?? others[e.key.toLowerCase()] ?? (pressing ? primary : null)
      if (!go || (pressing && (e.target as HTMLElement).closest('button, a, summary'))) return
      // Taken before the board sees it, which would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      go()
    }
    window.addEventListener('keydown', pressed, true)
    return () => window.removeEventListener('keydown', pressed, true)
  }, [])
}
