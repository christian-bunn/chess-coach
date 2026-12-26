import { useEffect, useRef } from 'react'
import { isTyping } from '../../ui/keys'

/** Enter and Space press the page's main button (unless the student is on another one); other keys do what's given, letters in
 * lower case. */
export function useKeys(primary: (() => void) | null, others: Record<string, () => void> = {}) {
  const latest = useRef({ primary, others })
  latest.current = { primary, others }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const { primary, others } = latest.current
      const enter = e.key === 'Enter' || e.key === ' '
      const go = enter ? primary : (others[e.key.length === 1 ? e.key.toLowerCase() : e.key] ?? null)
      if (!go || (enter && (e.target as HTMLElement).closest('button, a, summary'))) return
      // Taken before the board sees it, which would pick up the piece that was clicked last.
      e.preventDefault()
      e.stopPropagation()
      go()
    }
    // A button that was clicked lets go of the keyboard, so Enter is still for going on. `detail` counts the clicks of a
    // mouse or a finger; it's 0 when the button was pressed with a key.
    const clicked = (e: MouseEvent) => {
      const button = (e.target as HTMLElement).closest?.('button, summary')
      if (e.detail > 0 && button && button === document.activeElement && !button.closest('dialog')) (button as HTMLElement).blur()
    }
    window.addEventListener('keydown', pressed, true)
    window.addEventListener('click', clicked)
    return () => {
      window.removeEventListener('keydown', pressed, true)
      window.removeEventListener('click', clicked)
    }
  }, [])
}
