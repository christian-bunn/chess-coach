import { useEffect, useRef, useState } from 'react'
import { Button, Empty, Failed, Loading, Page } from '../../ui'
import { useKeys } from '../tactics/useKeys'
import { safe, type Done, type Question, type Said, type Truth } from './api'
import { Asked } from './Asked'
import { keep, type Kept } from './kept'

const BACK = { to: '/tactics', label: 'Tactics' }
/** The most one question can add to the round's time (seconds): longer than that, and they were somewhere else. */
const LONGEST = 300

/** A round, one move at a time. The engine checks each before it's asked, the next ones while this one is thought over. */
export function Round({ kept, onDone, onLeave }: { kept: Kept; onDone: (done: Done) => void; onLeave: () => void }) {
  const [run, setRun] = useState(kept)
  /** By place in the round: null for one that turned out to be nothing, with no other to take its place. */
  const [ready, setReady] = useState<(Question | null | undefined)[]>([])
  const [at, setAt] = useState(kept.at)
  const [answer, setAnswer] = useState<{ truth: Truth; right: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<{ error: string; retry: () => void } | null>(null)
  /** Getting the questions ready stopped here. It only matters once this place is reached. */
  const [stuck, setStuck] = useState<{ at: number; error: string } | null>(null)
  const [tries, setTries] = useState(0)
  const used = useRef(new Set([...kept.ids, ...kept.answers.map((a) => a.id)]))
  /** The next place to get ready. */
  const upTo = useRef(kept.at)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  // One after another, so that two places can't be given the same replacement.
  useEffect(() => {
    let current = true
    void (async () => {
      for (let i = upTo.current; i < kept.ids.length; i++) {
        try {
          const { question } = await safe.check(kept.ids[i], [...used.current])
          if (!current) return
          if (question) used.current.add(question.id)
          upTo.current = i + 1
          setReady((now) => {
            const next = [...now]
            next[i] = question
            return next
          })
        } catch (e) {
          if (current) setStuck({ at: i, error: (e as Error).message })
          return
        }
      }
    })()
    return () => {
      current = false
    }
  }, [tries])

  // Past the places with nothing in them.
  let place = at
  while (place < kept.ids.length && ready[place] === null) place++
  const over = place >= kept.ids.length
  const question = ready[place]
  const size = kept.ids.length - ready.filter((q) => q === null).length

  const since = useRef(Date.now())
  useEffect(() => {
    since.current = Date.now()
  }, [question?.id])
  /** The seconds since this was last asked. */
  const lap = () => {
    const now = Date.now()
    const seconds = Math.max(0, Math.min(LONGEST, (now - since.current) / 1000))
    since.current = now
    return seconds
  }

  const say = (said: boolean) => {
    if (!question || busy || answer) return
    setBusy(true)
    setFailed(null)
    safe.answer(question.id, said).then(
      ({ right, ...truth }) => {
        // A reload from here goes on to the next one: this has been answered, even if the page was left meanwhile.
        const now = { ...run, at: place + 1, answers: [...run.answers, { id: question.id, safe: said }], seconds: run.seconds + lap() }
        keep(now)
        if (!alive.current) return
        setBusy(false)
        setAt(place)
        setRun(now)
        setAnswer({ truth, right })
      },
      (e: Error) => {
        if (!alive.current) return
        setBusy(false)
        setFailed({ error: e.message, retry: () => say(said) })
      },
    )
  }
  const next = () => {
    const now = { ...run, seconds: run.seconds + lap() }
    keep(now)
    setRun(now)
    setAnswer(null)
    setAt(place + 1)
  }

  const sent = useRef(false)
  const finish = (answers: Said[], seconds: number) => {
    if (sent.current) return
    sent.current = true
    setFailed(null)
    safe.done(answers, seconds).then(
      (done) => {
        // It's recorded, whether or not the page is still open.
        keep(null)
        if (alive.current) onDone(done)
      },
      (e: Error) => {
        sent.current = false
        if (alive.current) setFailed({ error: e.message, retry: () => finish(answers, seconds) })
      },
    )
  }
  useEffect(() => {
    if (over && run.answers.length > 0) finish(run.answers, run.seconds)
  }, [over])

  useKeys(answer !== null, next, { others: question && !answer ? { s: () => say(true), l: () => say(false) } : {} })

  if (over || !question) {
    const waiting = !over && stuck?.at === place ? stuck : null
    return (
      <Page title="Safe or not?" back={BACK}>
        {over && run.answers.length === 0 ? (
          <Empty icon="search" title="Nothing left to ask this time" action={<Button onClick={onLeave}>Back</Button>}>
            The engine took a longer look at these moves, and none of them was clear enough to ask about.
          </Empty>
        ) : failed ? (
          <>
            <Failed error={`Your round isn’t saved yet. ${failed.error}`} onRetry={failed.retry} />
            <Button variant="quiet" onClick={onLeave}>Leave it and start again</Button>
          </>
        ) : waiting ? (
          <Failed error={waiting.error} onRetry={() => {
            setStuck(null)
            setTries((n) => n + 1)
          }} />
        ) : <Loading what={over ? 'Adding it up…' : 'The engine is checking the next move…'} />}
      </Page>
    )
  }
  const number = run.answers.length + (answer ? 0 : 1)
  const last = answer !== null && ready.slice(place + 1).every((q) => q === null) && ready.length === kept.ids.length
  return (
    <Asked
      key={question.id} question={question} truth={answer?.truth ?? null} right={answer?.right ?? false} back={BACK}
      meta={`${number} of ${Math.max(size, number)}`}
      way={answer && (
        <Button variant="primary" size="large" icon="forward" onClick={next}>{last || place + 1 >= kept.ids.length ? 'See how you did' : 'Next'}</Button>
      )}
    >
      {!answer && (
        <>
          <p>Is it safe, or does it lose something? Look at what your opponent could do next.</p>
          <div className="safe-answers">
            <Button size="large" icon="check" title="Safe (S)" disabled={busy} onClick={() => say(true)}>Safe <kbd>S</kbd></Button>
            <Button size="large" icon="cross" title="It loses something (L)" disabled={busy} onClick={() => say(false)}>It loses something <kbd>L</kbd></Button>
          </div>
        </>
      )}
      {failed && <Failed error={failed.error} onRetry={failed.retry} />}
    </Asked>
  )
}
