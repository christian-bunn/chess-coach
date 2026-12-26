const KEY = 'chess-coach.games.list'

/** The list of games as it was last narrowed down, so the way back from a game leads to the same one. */
export function rememberList(query: URLSearchParams) {
  try {
    sessionStorage.setItem(KEY, query.toString())
  } catch {
    // Then the way back leads to all of them.
  }
}

export function lastList(): string {
  try {
    const query = sessionStorage.getItem(KEY)
    return `/analyse/games${query ? `?${query}` : ''}`
  } catch {
    return '/analyse/games'
  }
}
