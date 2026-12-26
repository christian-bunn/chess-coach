import type { Speed } from './api'

const KEY = 'chess-coach.games.speeds'
const USUAL: Speed[] = ['rapid', 'blitz', 'classical', 'daily']

/** The kinds of game last asked for, so that getting the new ones asks for the same. */
export function rememberSpeeds(speeds: Speed[]) {
  try {
    localStorage.setItem(KEY, speeds.join(','))
  } catch {
    // Then it's the usual ones next time.
  }
}

export function lastSpeeds(): Speed[] {
  try {
    const kept = (localStorage.getItem(KEY) ?? '').split(',').filter((s): s is Speed => s === 'bullet' || USUAL.includes(s as Speed))
    return kept.length ? kept : USUAL
  } catch {
    return USUAL
  }
}
