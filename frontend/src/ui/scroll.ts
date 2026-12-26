import { useEffect } from 'react'

// Each entry in the browser's history remembers how far down its page was, so Back returns to the place that was
// left and not to the top of a long list. An entry is known by a number kept in its history state.
const places = new Map<number, number>()
let next = 1
/** Between an address changing and the new page being put where it belongs: scrolling then isn't the student's. */
let settling = false
let wanted: number | undefined

const place = () => (window.history.state as { place?: number } | null)?.place
const content = () => document.querySelector<HTMLElement>('.content')

// Before the page changes: where the entry being arrived at was left, if it has been seen before.
window.addEventListener('hashchange', () => {
  const id = place()
  wanted = id === undefined ? undefined : places.get(id)
  settling = true
})

/** Call with the whole address. A page come to for the first time starts at the top; one come back to is put where
 * it was, trying for a moment because lists fill in after the page opens. */
export function useScrollMemory(address: string) {
  useEffect(() => {
    const box = content()
    if (!box) return
    const scrolled = () => {
      const id = place()
      if (!settling && id !== undefined) places.set(id, box.scrollTop)
    }
    box.addEventListener('scroll', scrolled, { passive: true })
    return () => box.removeEventListener('scroll', scrolled)
  }, [])

  useEffect(() => {
    const box = content()
    if (!box) return
    if (place() === undefined) {
      window.history.replaceState({ ...(window.history.state as object | null), place: next++ }, '')
      box.scrollTo({ top: 0 })
      settling = false
      return
    }
    const top = wanted
    if (top === undefined || Math.abs(box.scrollTop - top) < 2) {
      settling = false
      return
    }
    let tries = 0
    const done = () => {
      window.clearInterval(timer)
      settling = false
    }
    const put = () => {
      box.scrollTop = top
      if (Math.abs(box.scrollTop - top) < 2 || ++tries > 24) done()
    }
    const timer = window.setInterval(put, 50)
    put()
    // The student scrolling for themselves ends it.
    const theirs = ['wheel', 'touchstart', 'keydown', 'mousedown'] as const
    theirs.forEach((kind) => window.addEventListener(kind, done, { once: true, passive: true }))
    return () => {
      done()
      theirs.forEach((kind) => window.removeEventListener(kind, done))
    }
  }, [address])
}
