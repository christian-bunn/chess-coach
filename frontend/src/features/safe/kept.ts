import type { Done, Said } from './api'

/** A round that's going on. It's kept in this tab, so a reload picks it up where it was. */
export interface Kept {
  ids: string[]
  /** How far along them it is. */
  at: number
  answers: Said[]
  seconds: number
}

const ROUND = 'chess-coach.safe.round'
const DONE = 'chess-coach.safe.done'

function read<T>(key: string): T | null {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? 'null') as T | null
  } catch {
    return null
  }
}

function write(key: string, value: unknown) {
  try {
    if (value === null) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify(value))
  } catch {
    // It only means a reload starts over.
  }
}

export const recall = () => read<Kept>(ROUND)
export const keep = (round: Kept | null) => write(ROUND, round)

// The results belong to the page they were first shown on: the browser's Back finds them after a look at a game, and a
// link to this page starts afresh.
const page = () => (window.history.state as { safe?: string } | null)?.safe

export function recallDone(): Done | null {
  const done = read<Done>(DONE)
  return done && done.at === page() ? done : null
}

export const forgetDone = () => write(DONE, null)

export function keepDone(done: Done) {
  write(DONE, done)
  window.history.replaceState({ ...(window.history.state as object | null), safe: done.at }, '')
}
