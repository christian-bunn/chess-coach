import { useEffect, useRef, useState } from 'react'
import { SAVED, request } from './api'
import type { Plan } from './features/home/api'
import { Link, useRoute } from './router'
import { Button, Icon, Ring } from './ui'

/** Today's plan, kept up to date wherever the student is: asked for again when something has been finished. */
export function useToday(connection: number): { plan: Plan | null; justDone: { title: string; next: { title: string; page: string } | null } | null; dismiss: () => void } {
  const { path } = useRoute()
  const [plan, setPlan] = useState<Plan | null>(null)
  const [justDone, setJustDone] = useState<ReturnType<typeof useToday>['justDone']>(null)
  const before = useRef<Plan | null>(null)

  useEffect(() => {
    let timer = 0
    const refresh = () =>
      request<{ plan: Plan | null }>('/home').then(({ plan: now }) => {
        const was = before.current
        before.current = now
        setPlan(now)
        // Only what was finished just now, in the same day's plan.
        if (!was || !now || was.day !== now.day) return
        const finished = now.tasks.find((t) => t.complete && was.tasks.some((w) => w.id === t.id && !w.complete))
        if (!finished) return
        const next = now.tasks.find((t) => t.id === now.next)
        setJustDone({ title: finished.title, next: next ? { title: next.title, page: next.page } : null })
      }, () => {}) // the counter just stays as it was
    // Several things can be saved at once (a puzzle, then its rating), so wait a moment.
    const soon = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(refresh, 700)
    }
    soon()
    // Asked again when something is saved, when the coach comes back, and when the window is looked at again (it may
    // have been open since yesterday).
    const seen = () => document.visibilityState === 'visible' && soon()
    window.addEventListener(SAVED, soon)
    document.addEventListener('visibilitychange', seen)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener(SAVED, soon)
      document.removeEventListener('visibilitychange', seen)
    }
  }, [connection])

  // The note goes away by itself, and when the student moves on.
  useEffect(() => setJustDone(null), [path])
  useEffect(() => {
    if (!justDone) return
    const timer = window.setTimeout(() => setJustDone(null), 9000)
    return () => window.clearTimeout(timer)
  }, [justDone])

  return { plan, justDone, dismiss: () => setJustDone(null) }
}

/** How far through today's plan, in the sidebar. */
export function TodayCount({ plan }: { plan: Plan | null }) {
  if (!plan || plan.total === 0) return null
  return (
    <Link to="/" className="today-count" title={plan.finished ? "Today's plan is done" : `${plan.done} of ${plan.total} done today`}>
      <Ring value={plan.done / plan.total} size={36}>
        {plan.finished ? <Icon name="check" size={17} /> : <small>{plan.done}</small>}
      </Ring>
      <span>
        <strong>Today</strong>
        {plan.finished ? 'All done' : `${plan.done} of ${plan.total} done`}
      </span>
    </Link>
  )
}

/** "Done: 10 tactics on forks", with what's next. */
export function JustDone({ done, onClose }: { done: NonNullable<ReturnType<typeof useToday>['justDone']>; onClose: () => void }) {
  return (
    <div className="just-done" role="status">
      <Icon name="check" size={22} />
      <div>
        <strong>{done.title}: done</strong>
        <span>{done.next ? `Next: ${done.next.title}` : "That's today's plan finished. Nice work."}</span>
      </div>
      {done.next && <Button size="small" variant="primary" to={done.next.page}>Go</Button>}
      <Button variant="quiet" size="small" icon="cross" aria-label="Close" onClick={onClose} />
    </div>
  )
}
