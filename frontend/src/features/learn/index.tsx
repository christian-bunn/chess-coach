import { useEffect, useState } from 'react'
import { api, request } from '../../api'
import { Button, Card, Chip, Grid, Icon, Page, ProgressBar, type IconName } from '../../ui'
import './learn.css'

/** How far along one part of Learn is, for its card. */
interface Standing {
  /** 0 to 1, for the bar; leave out where there's nothing to finish. */
  done?: number
  /** "3 of 19 done" */
  text: string
  /** How many reviews are waiting. */
  due?: number
  /** What comes next. */
  next?: Next
}

interface Next {
  /** "Is that piece safe?" */
  title: string
  /** Where it is. */
  to: string
  /** It's a review that's waiting, not something new. */
  due: boolean
}

interface Part {
  to: string
  icon: IconName
  title: string
  text: string
  /** Asks the feature how the student is getting on. Left out for parts with nothing to track. */
  standing?: () => Promise<Standing>
}

interface Counts {
  total: number
  /** Solved, or won or held, at least once. */
  done: number
  due: number
}

/** The next drill or pattern, as the endgames send it. */
interface NextDrill {
  id: string
  title: string
  due: boolean
}

const PARTS: Part[] = [
  {
    to: '/learn/basics',
    icon: 'bulb',
    title: 'Fundamentals',
    text: 'Short lessons on what wins and loses games: safe pieces, good habits, the basic tactics.',
    standing: async () => {
      const { lessons, next } = await request<{
        lessons: { id: string; title: string; progress: { finished: string | null } | null }[]
        next: string | null
      }>('/lessons')
      const done = lessons.filter((l) => l.progress?.finished).length
      const lesson = lessons.find((l) => l.id === next)
      return {
        done: done / lessons.length,
        text: `${done} of ${lessons.length} lessons done`,
        next: lesson && { title: lesson.title, to: `/learn/basics/${lesson.id}`, due: false },
      }
    },
  },
  {
    to: '/learn/courses',
    icon: 'book',
    title: 'Opening courses',
    text: "The lines you'll really meet, a few moves deep, with the plan in plain words.",
    standing: async () => {
      const [courses, { next }] = await Promise.all([
        api.courses.list(),
        request<{ next: { kind: string; course: string; name: string; line: string; title: string } | null }>('/courses/next'),
      ])
      const total = courses.reduce((n, c) => n + c.total, 0)
      const learned = courses.reduce((n, c) => n + c.learned, 0)
      return {
        done: total ? learned / total : 0,
        text: `${learned} of ${total} lines learned, in ${courses.length} courses`,
        due: courses.reduce((n, c) => n + c.due, 0),
        next: next
          ? { title: `${next.name}, ${next.title}`, to: `/learn/courses/${next.course}?line=${encodeURIComponent(next.line)}`, due: next.kind === 'review' }
          : undefined,
      }
    },
  },
  {
    to: '/learn/mates',
    icon: 'crown',
    title: 'Checkmates',
    text: 'The patterns that finish games, then finding them in real positions.',
    standing: async () => {
      const { summary, next } = await request<{ summary: Counts; next: NextDrill | null }>('/endgames/mates')
      return {
        done: summary.done / summary.total,
        text: `${summary.done} of ${summary.total} patterns done`,
        due: summary.due,
        next: next ? { title: next.title, to: `/learn/mates/${next.id}`, due: next.due } : undefined,
      }
    },
  },
  {
    to: '/learn/endgames',
    icon: 'king',
    title: 'Endgames',
    text: 'The endings every player needs, played out against the engine until you can do them cold.',
    standing: async () => {
      const { summary, next } = await request<{ summary: Counts; next: NextDrill | null }>('/endgames')
      return {
        done: summary.done / summary.total,
        text: `${summary.done} of ${summary.total} drills done`,
        due: summary.due,
        next: next ? { title: next.title, to: `/learn/endgames/${next.id}`, due: next.due } : undefined,
      }
    },
  },
  {
    to: '/learn/vision',
    icon: 'eye',
    title: 'Board vision',
    text: 'Short drills for seeing the board: squares, knight moves, undefended pieces, and following a line in your head.',
    standing: async () => {
      const { drills, levels, next } = await request<{
        drills: { id: string; title: string; level: number; runs: number }[]
        levels: number
        next: string
      }>('/lessons/vision')
      const drill = drills.find((d) => d.id === next)
      const runs = drills.reduce((n, d) => n + d.runs, 0)
      const top = Math.max(...drills.map((d) => d.level))
      return {
        text: runs ? `${runs} run${runs === 1 ? '' : 's'} so far, up to level ${top} of ${levels}` : `${drills.length} drills, a minute or two each`,
        next: drill && { title: drill.title, to: `/learn/vision/${drill.id}`, due: false },
      }
    },
  },
  {
    to: '/learn/explorer',
    icon: 'compass',
    title: 'Opening explorer',
    text: 'All 3,865 named openings, to look through and practise.',
    standing: async () => {
      const { entries, total, due } = await api.repertoire.list()
      return {
        text: total ? `${total} opening${total === 1 ? '' : 's'} in your repertoire` : 'Keep the ones you play in a repertoire',
        due,
        // They come the soonest due first.
        next: due ? { title: entries[0].name, to: '/learn/explorer', due: true } : undefined,
      }
    },
  },
]

/** The one thing to do next: a review that's waiting, or else the next new thing, from the first part that has one. */
function pickNext(standings: (Standing | null)[]): { part: Part; next: Next } | null {
  const all = PARTS.flatMap((part, i) => {
    const next = standings[i]?.next
    return next ? [{ part, next }] : []
  })
  return all.find(({ next }) => next.due) ?? all[0] ?? null
}

function PartCard({ part, standing }: { part: Part; standing: Standing | null }) {
  return (
    <Card to={part.to} className="learn-card">
      <div className="learn-card-top">
        <Icon name={part.icon} size={30} />
        {!!standing?.due && <Chip tone="accent">{standing.due} due</Chip>}
      </div>
      <h2>{part.title}</h2>
      <p>{part.text}</p>
      {standing && (
        <div className="learn-standing">
          {standing.done !== undefined && <ProgressBar value={standing.done} label={standing.text} />}
          <span>{standing.text}</span>
          {standing.next && (
            <span>
              Next: <strong>{standing.next.title}</strong>
            </span>
          )}
        </div>
      )}
    </Card>
  )
}

export default function LearnPage() {
  // How each part is going; undefined until it's answered, null if it couldn't be asked. Its card then just describes it.
  const [standings, setStandings] = useState<(Standing | null | undefined)[]>(() => PARTS.map(() => undefined))
  useEffect(() => {
    let current = true
    PARTS.forEach((part, i) => {
      const answer = (standing: Standing | null) => current && setStandings((all) => all.map((s, at) => (at === i ? standing : s)))
      if (part.standing) part.standing().then(answer, () => answer(null))
      else answer(null)
    })
    return () => {
      current = false
    }
  }, [])
  // Only once they've all answered, so what it says doesn't change under the student's finger.
  const go = standings.every((s) => s !== undefined) ? pickNext(standings as (Standing | null)[]) : null
  return (
    <Page title="Learn" intro="Work through these a little at a time.">
      {go && (
        <div className="card learn-next">
          <div>
            <p className="muted">{go.part.title}: {go.next.due ? 'due for review' : 'next up'}</p>
            <h2>{go.next.title}</h2>
          </div>
          <Button variant="primary" size="large" to={go.next.to}>Continue</Button>
        </div>
      )}
      <Grid min={300}>
        {PARTS.map((part, i) => (
          <PartCard key={part.to} part={part} standing={standings[i] ?? null} />
        ))}
      </Grid>
    </Page>
  )
}
