import { useEffect, useState } from 'react'
import { request } from '../../api'
import { Card, Chip, Grid, Icon, Page, ProgressBar, type IconName } from '../../ui'
import './learn.css'

/** How far along one part of Learn is, for its card. */
interface Standing {
  /** 0 to 1, for the bar; leave out where there's nothing to finish. */
  done?: number
  /** "3 of 19 done" */
  text: string
  /** How many reviews are waiting. */
  due?: number
  /** What comes next: "Is that piece safe?" */
  next?: string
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
  tried: number
  due: number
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
      return {
        done: done / lessons.length,
        text: `${done} of ${lessons.length} lessons done`,
        next: lessons.find((l) => l.id === next)?.title,
      }
    },
  },
  {
    to: '/learn/courses',
    icon: 'book',
    title: 'Opening courses',
    text: "The lines you'll really meet, a few moves deep, with the plan in plain words.",
    standing: async () => {
      const courses = await request<{ total: number; learned: number; due: number }[]>('/courses')
      const total = courses.reduce((n, c) => n + c.total, 0)
      const learned = courses.reduce((n, c) => n + c.learned, 0)
      return {
        done: total ? learned / total : 0,
        text: `${learned} of ${total} lines learned, in ${courses.length} courses`,
        due: courses.reduce((n, c) => n + c.due, 0),
      }
    },
  },
  {
    to: '/learn/mates',
    icon: 'crown',
    title: 'Checkmates',
    text: 'The patterns that finish games, then finding them in real positions.',
    standing: async () => {
      const { summary, next } = await request<{ summary: Counts; next: { title: string } | null }>('/endgames/mates')
      return { done: summary.tried / summary.total, text: `${summary.tried} of ${summary.total} patterns tried`, due: summary.due, next: next?.title }
    },
  },
  {
    to: '/learn/endgames',
    icon: 'king',
    title: 'Endgames',
    text: 'The endings every player needs, played out against the engine until you can do them cold.',
    standing: async () => {
      const { summary, next } = await request<{ summary: Counts; next: { kind: string; title: string } | null }>('/endgames')
      return {
        done: summary.tried / summary.total,
        text: `${summary.tried} of ${summary.total} drills tried`,
        due: summary.due,
        next: next?.kind === 'endgame' ? next.title : undefined,
      }
    },
  },
  {
    to: '/learn/vision',
    icon: 'eye',
    title: 'Board vision',
    text: 'Quick drills for seeing the board: squares, knight moves, undefended pieces.',
    standing: async () => {
      const { drills, levels } = await request<{ drills: { level: number; runs: number }[]; levels: number }>('/lessons/vision')
      const runs = drills.reduce((n, d) => n + d.runs, 0)
      const top = Math.max(...drills.map((d) => d.level))
      return { text: runs ? `${runs} run${runs === 1 ? '' : 's'} so far, up to level ${top} of ${levels}` : `${drills.length} drills, a minute or two each` }
    },
  },
  {
    to: '/learn/explorer',
    icon: 'compass',
    title: 'Opening explorer',
    text: 'All 3,865 named openings, to look through and practise.',
  },
]

function PartCard({ part }: { part: Part }) {
  const [standing, setStanding] = useState<Standing | null>(null)
  useEffect(() => {
    // A part that can't be asked just shows its description.
    part.standing?.().then(setStanding, () => {})
  }, [part])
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
              Next: <strong>{standing.next}</strong>
            </span>
          )}
        </div>
      )}
    </Card>
  )
}

export default function LearnPage() {
  return (
    <Page title="Learn" intro="Work through these a little at a time. Home picks the next one for you.">
      <Grid min={300}>
        {PARTS.map((part) => (
          <PartCard key={part.to} part={part} />
        ))}
      </Grid>
    </Page>
  )
}
