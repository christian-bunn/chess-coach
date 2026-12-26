import { useEffect, type ReactNode } from 'react'

// The browser's tab and its history say where you are: the page, then the section it's in.
let section = ''
let page: string | null = null

function apply() {
  const parts = section ? [page !== section ? page : null, section] : []
  document.title = [...parts, 'Chess Coach'].filter(Boolean).join(' · ')
}

/** Which part of the app is showing ("Tactics"); nothing for Home. */
export function setSection(name: string) {
  section = name
  apply()
}

/** The page's own name, where it has one in words. */
export function useTitle(title: ReactNode) {
  const name = typeof title === 'string' ? title : null
  useEffect(() => {
    if (!name) return
    page = name
    apply()
    return () => {
      if (page === name) page = null
      apply()
    }
  }, [name])
}
