import type { Drill, DrillDetail } from './api'

export const LIST = '/tactics/finish'
export const addressOf = (id: string) => `${LIST}/${encodeURIComponent(id)}`

export const against = (drill: Drill) => `Against ${drill.opponent ?? 'an opponent'}`

/** Where a drill comes from. */
export const cameFrom = (drill: Drill) =>
  `From your game against ${drill.opponent ?? 'an opponent'}, move ${drill.move}. You were winning, and ${
    drill.outcome === 'draw' ? 'it ended in a draw' : 'you lost it'
  }.`

/** What it takes to win it. */
export const goalText = ({ goal, budget, hold, overwhelming }: DrillDetail) =>
  goal === 'mate'
    ? `Your lead is already overwhelming here, so only checkmate counts. You have ${budget} moves.`
    : `Give checkmate, or bring your winning chances up to ${overwhelming}% and keep them there for ${hold} of your moves in a row. You have ${budget} moves.`
