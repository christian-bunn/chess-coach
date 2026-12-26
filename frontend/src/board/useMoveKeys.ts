import { useEffect, useRef } from 'react'
import { isTyping } from '../ui/keys'

/** Where the arrow keys take the board. Leave one out and its key does nothing. */
export interface Steps {
  back?: () => void
  forward?: () => void
  first?: () => void
  last?: () => void
}

const KEYS: Record<string, keyof Steps> = {
  ArrowLeft: 'back',
  ArrowRight: 'forward',
  ArrowUp: 'first',
  Home: 'first',
  ArrowDown: 'last',
  End: 'last',
}

/** The keys every board with a line of moves answers to: Left and Right step through them, Up (or Home) and Down
 * (or End) go to the first and the last. Holding a key keeps stepping. Null turns them off. */
export function useMoveKeys(steps: Steps | null) {
  const latest = useRef(steps)
  latest.current = steps
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      const steps = latest.current
      const step = KEYS[e.key]
      if (!steps || !step || isTyping(e) || e.shiftKey) return
      // A row of choices or a slider has its own use for the arrows.
      if ((e.target as HTMLElement).closest?.('[role="slider"], [role="radiogroup"], [role="tablist"], [role="listbox"], [role="menu"]')) return
      const go = steps[step]
      if (!go) return
      e.preventDefault()
      go()
    }
    window.addEventListener('keydown', pressed)
    return () => window.removeEventListener('keydown', pressed)
  }, [])
}
