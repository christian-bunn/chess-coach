// Days come from the backend as "2026-12-26", already the student's own. They're handled as whole days, never as
// moments, so no time zone can move one to the day before.

const DAY = 86_400_000

/** A day as a number, counting up by one a day. */
export const dayNumber = (day: string) => Date.parse(`${day}T00:00:00Z`) / DAY

/** "Sat 26 Dec", or whatever `options` ask for. */
export function formatDay(day: string | number, options: Intl.DateTimeFormatOptions = { weekday: 'short', day: 'numeric', month: 'short' }) {
  const n = typeof day === 'number' ? day : dayNumber(day)
  return new Date(n * DAY).toLocaleDateString('en-AU', { ...options, timeZone: 'UTC' }).replaceAll(',', '')
}

/** "25 min", "1 h 5 min". */
export function formatMinutes(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  if (!hours) return `${minutes} min`
  return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`
}
