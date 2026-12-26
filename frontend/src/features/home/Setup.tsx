import { useEffect, useRef, useState } from 'react'
import { Button, Failed, Icon } from '../../ui'
import { isTyping } from '../../ui/keys'
import { homeApi, type Home, type Profile, type ProfileOptions } from './api'

type Answers = Partial<Pick<Profile, 'level' | 'focus' | 'minutes' | 'days'>>

interface Question {
  field: keyof Answers
  title: string
  about: string
  choices: { value: string | number; name: string; about?: string }[]
}

const SESSION: Record<number, string> = {
  10: 'A few puzzles and a short game',
  20: 'Puzzles, reviews and a game',
  30: 'A longer game, and something new',
  45: 'More of everything',
  60: 'A proper training session',
}

const questions = (options: ProfileOptions): Question[] => [
  {
    field: 'level',
    title: 'How much chess have you played?',
    about: 'A rough idea is plenty. Your ratings will find the right level as you go.',
    choices: options.levels.map((l) => ({ value: l.id, name: l.name, about: l.description })),
  },
  {
    field: 'focus',
    title: 'What do you want most?',
    about: 'You\'ll get a bit of everything, with more of this.',
    choices: options.focuses.map((f) => ({ value: f.id, name: f.name, about: f.description })),
  },
  {
    field: 'minutes',
    title: 'How long do you have on a day you practise?',
    about: 'Each day\'s plan is made to fit.',
    choices: options.minutes.map((m) => ({ value: m, name: `${m} minutes`, about: SESSION[m] })),
  },
  {
    field: 'days',
    title: 'How many days a week?',
    about: 'It\'s a goal, not a rule. Missing a day is fine.',
    choices: options.days.map((d) => ({ value: d, name: String(d) })),
  },
]

/** The first-run questions, one at a time: choosing an answer goes on to the next, and the last one makes the plan. */
export function Setup({ options, onDone }: { options: ProfileOptions; onDone: (home: Home) => void }) {
  const [step, setStep] = useState(0)
  const [answers, setAnswers] = useState<Answers>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const all = questions(options)
  const question = all[step]

  const finish = (given: Answers) => {
    setSaving(true)
    setError(null)
    homeApi.saveProfile({ ...given, finished: true }).then(onDone, (e: Error) => {
      setError(e.message)
      setSaving(false)
    })
  }
  const choose = (value: string | number) => {
    if (saving) return
    const given = { ...answers, [question.field]: value }
    setAnswers(given)
    if (step + 1 < all.length) setStep(step + 1)
    else finish(given)
  }

  // A new question takes the focus, so it's read out and Tab goes on from there.
  const asked = useRef(0)
  useEffect(() => {
    if (asked.current !== step) heading.current?.focus()
    asked.current = step
  }, [step])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || e.repeat) return
      const choice = question.choices[Number(e.key) - 1]
      if (/^[1-9]$/.test(e.key) && choice) choose(choice.value)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  return (
    <div className="page home-setup">
      <header className="home-setup-head">
        <div className="home-setup-steps" role="img" aria-label={`Question ${step + 1} of ${all.length}`}>
          {all.map((q, i) => <span key={q.field} className={i < step ? 'done' : i === step ? 'now' : ''} />)}
        </div>
        <h1 ref={heading} tabIndex={-1}>{question.title}</h1>
        <p className="muted">{question.about}</p>
      </header>
      <div className={`home-choices ${question.field}`} role="group" aria-label={question.title}>
        {question.choices.map((c) => (
          <button
            key={c.value} type="button" className={answers[question.field] === c.value ? 'active' : ''}
            aria-pressed={answers[question.field] === c.value} disabled={saving} onClick={() => choose(c.value)}
          >
            <strong>{c.name}</strong>
            {c.about && <span>{c.about}</span>}
          </button>
        ))}
      </div>
      {error && <Failed error={error} onRetry={() => finish(answers)} />}
      <footer className="home-setup-foot">
        {step > 0 && !saving && <Button variant="quiet" icon="back" onClick={() => setStep(step - 1)}>Back</Button>}
        {saving ? (
          <p className="muted" role="status"><Icon name="target" /> Making today's plan…</p>
        ) : (
          <Button variant="quiet" onClick={() => finish(answers)}>{step ? 'Skip the rest' : 'Skip the questions'}</Button>
        )}
      </footer>
      {step === 0 && <p className="muted home-setup-note">Four quick questions. Anything you've already done here is kept.</p>}
    </div>
  )
}
