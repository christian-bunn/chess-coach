import { useState } from 'react'
import { Button, Card, Grid, Icon, ProgressBar, Section, type IconName } from '../../ui'
import type { Milestone } from '../home/api'
import { dayNumber, formatDay } from '../home/days'

const ICONS: Record<Milestone['group'], IconName> = { play: 'pawn', tactics: 'target', learn: 'book', habit: 'flame' }
const GROUPS: { id: Milestone['group']; name: string }[] = [
  { id: 'play', name: 'Playing' }, { id: 'tactics', name: 'Tactics' }, { id: 'learn', name: 'Learning' }, { id: 'habit', name: 'Habit' },
]
const NEXT = 6
const NEWEST = 4

/** "beat-1200" and "beat-1400" are steps of one ladder, and only the next step is worth showing. */
function nextSteps(milestones: Milestone[]): Milestone[] {
  const ladders = new Set<string>()
  return milestones.filter((m) => {
    const ladder = m.id.replace(/-\d+$/, '')
    if (m.reached || ladders.has(ladder)) return false
    ladders.add(ladder)
    return true
  })
}

function One({ milestone: m }: { milestone: Milestone }) {
  return (
    <Card className={`progress-milestone ${m.reached ? 'reached' : ''}`}>
      <span className="progress-medal"><Icon name={m.reached ? 'trophy' : ICONS[m.group]} size={22} /></span>
      <div>
        <h3>{m.title}</h3>
        <p>{m.description}</p>
        {m.reached ? (
          <span className="progress-reached">Reached {formatDay(m.reached, { day: 'numeric', month: 'long', year: 'numeric' })}</span>
        ) : (
          <>
            <ProgressBar value={m.fraction} label={`Progress towards ${m.title}`} />
            <span className="muted">{m.note || 'Not started'}</span>
          </>
        )}
      </div>
    </Card>
  )
}

/** What's been reached, newest first, and what's closest; the rest on request. */
export function Milestones({ milestones }: { milestones: Milestone[] }) {
  const [all, setAll] = useState(false)
  const reached = milestones.filter((m) => m.reached).sort((a, b) => dayNumber(b.reached!) - dayNumber(a.reached!))
  // The furthest along first; where that's equal (at the start, everything is), one of each group in turn.
  const steps = nextSteps(milestones)
  const inGroup = (m: Milestone) => steps.filter((s) => s.group === m.group).indexOf(m)
  const closest = [...steps].sort((a, b) => b.fraction - a.fraction || inGroup(a) - inGroup(b))
  const show = (list: Milestone[]) => <Grid min={300} rows>{list.map((m) => <One key={m.id} milestone={m} />)}</Grid>
  return (
    <Section title="Milestones" aside={<span className="muted">{reached.length} of {milestones.length} reached</span>}>
      {all ? GROUPS.map((g) => (
        <div key={g.id} className="progress-group">
          <h3>{g.name}</h3>
          {show(milestones.filter((m) => m.group === g.id))}
        </div>
      )) : (
        <>
          {reached.length > 0 && (
            <Card className="progress-newest">
              <ul>
                {reached.slice(0, NEWEST).map((m) => (
                  <li key={m.id}>
                    <span className="progress-medal"><Icon name="trophy" size={20} /></span>
                    <span><strong>{m.title}</strong><span>{m.description}</span></span>
                    <time dateTime={m.reached!}>{formatDay(m.reached!, { day: 'numeric', month: 'short', year: 'numeric' })}</time>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {closest.length > 0 && (
            <div className="progress-group">
              <h3>{reached.length ? 'Closest now' : 'Where to start'}</h3>
              {show(closest.slice(0, NEXT))}
            </div>
          )}
        </>
      )}
      <div className="progress-all"><Button icon={all ? undefined : 'layers'} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${milestones.length}`}</Button></div>
    </Section>
  )
}
