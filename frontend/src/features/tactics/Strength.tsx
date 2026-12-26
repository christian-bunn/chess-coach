import { ProgressBar } from '../../ui'
import type { ThemeRecord } from './api'

/** How the student does at a theme: solved at the first try lately, and how that compares with the rest of their
 * puzzles. Says so when there's too little to go on. */
export function Strength({ theme, own }: { theme: ThemeRecord; own?: number }) {
  const { success, rating, done } = theme
  if (success === null || rating === null) {
    return <p className="tactics-strength muted">{done ? `${done} done so far` : 'Not tried yet'}</p>
  }
  const gap = own === undefined ? 0 : rating - own
  const compared = own === undefined ? '' : gap >= 25 ? ', stronger than your usual' : gap <= -25 ? ', weaker than your usual' : ', about your usual'
  const percent = Math.round(success * 100)
  return (
    <div className="tactics-strength">
      <span><strong>{percent}%</strong> <span className="muted">at the first try{compared}</span></span>
      <ProgressBar value={success} label={`${percent}% solved at the first try`} tone={theme.weak ? 'accent' : 'good'} />
    </div>
  )
}
