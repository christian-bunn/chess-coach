import { useEffect, useRef } from 'react'
import { isTyping } from '../../ui/keys'

/** Enter, and Space beside a board, do the one obvious thing while `on` is true; other keys can be given too, letters
 * in lower case. A key pressed on a button or a link keeps its own meaning, and on a page that scrolls (`scrolls`) so
 * does Space. A button that was clicked with the mouse lets go of the keyboard, so those keys still work afterwards. */
export function useKeys(on: boolean, go: () => void, { others = {}, scrolls = false }: { others?: Record<string, () => void>; scrolls?: boolean } = {}) {
  const latest = useRef({ on, go, others, scrolls })
  latest.current = { on, go, others, scrolls }
  useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const { on, go, others, scrolls } = latest.current
      const other = others[e.key.length === 1 ? e.key.toLowerCase() : e.key]
      if (other) {
        // Nobody else gets it: a letter that names a square here would turn the board round in BoardStage.
        e.preventDefault()
        e.stopPropagation()
        other()
      } else if (on && (e.key === 'Enter' || (e.key === ' ' && !scrolls)) && !(e.target as HTMLElement).closest('button, a, summary')) {
        // Taken before the board sees it: a piece that was clicked last would be picked up by it.
        e.preventDefault()
        e.stopPropagation()
        go()
      }
    }
    // `detail` counts the clicks of a mouse or a finger; it's 0 when the button was pressed with a key.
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
