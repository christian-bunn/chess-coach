import { useState } from 'react'
import { Icon, Tabs, type IconName } from '../../ui'
import type { Period, Progress } from '../home/api'
import { formatMinutes } from '../home/days'

const KINDS: Record<string, { name: string; icon: IconName }> = {
  game: { name: 'Games', icon: 'pawn' },
  tactic: { name: 'Tactics puzzles', icon: 'target' },
  run: { name: 'Survival and Sprint', icon: 'bolt' },
  mistake: { name: 'Your own mistakes', icon: 'refresh' },
  safe: { name: 'Safe or not', icon: 'shield' },
  spot: { name: 'Is there a tactic', icon: 'question' },
  finish: { name: 'Wins that got away', icon: 'flag' },
  line: { name: 'Course lines', icon: 'book' },
  opening: { name: 'Repertoire openings', icon: 'compass' },
  endgame: { name: 'Endgames', icon: 'king' },
  mate: { name: 'Checkmates', icon: 'crown' },
  lesson: { name: 'Lessons', icon: 'bulb' },
  vision: { name: 'Board vision', icon: 'eye' },
  guess: { name: 'Guess the move', icon: 'bubble' },
}

/** Where the time went, and how it's going, by kind of practice. */
export function Practice({ totals }: { totals: Progress['totals'] }) {
  const [period, setPeriod] = useState<Period>(totals.week.length ? 'week' : totals.month.length ? 'month' : 'all')
  const rows = [...totals[period]].sort((a, b) => b.minutes - a.minutes)
  const most = Math.max(...rows.map((r) => r.minutes), 1)
  const all = rows.reduce((n, r) => n + r.minutes, 0)
  return (
    <div className="card progress-practice">
      <div className="progress-practice-head">
        <Tabs
          label="Period" value={period} onChange={setPeriod}
          options={[{ id: 'week', label: '7 days' }, { id: 'month', label: '30 days' }, { id: 'all', label: 'All time' }]}
        />
        {all > 0 && <span className="muted">About {formatMinutes(all)} in all</span>}
      </div>
      {rows.length === 0 ? (
        <p className="muted">Nothing in {period === 'week' ? 'the last 7 days' : 'the last 30 days'}. A longer period will show what came before.</p>
      ) : (
        <>
          <table>
            <thead><tr><th>Practice</th><th>Time</th><th className="number">Done</th><th className="number">Success</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.kind}>
                  <td><span className="progress-kind"><Icon name={KINDS[r.kind]?.icon ?? 'star'} />{KINDS[r.kind]?.name ?? r.kind}</span></td>
                  <td>
                    <span className="progress-time"><i style={{ width: `${(r.minutes / most) * 100}%` }} /></span>
                    <span className="progress-time-text">{formatMinutes(r.minutes)}</span>
                  </td>
                  <td className="number">{r.count.toLocaleString('en-AU')}</td>
                  <td className="number">{r.success === null ? <span className="muted" title="Nothing to pass or fail">–</span> : `${Math.round(r.success * 100)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted progress-note">
            Success is getting it right the first time. For games it's your score: a win is 1, a draw is half. Times are approximate.
          </p>
        </>
      )}
    </div>
  )
}
