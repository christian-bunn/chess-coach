import { useEffect, useState, type FormEvent } from 'react'
import { Button, Callout, Failed, Loading, Page, Section } from '../../ui'
import './feedback.css'
import { LONGEST, answersSeen, day, feedbackApi, type Note } from './notes'
import { trail } from './trail'

// A note that's half written, kept so that leaving the page (or the phone putting the app away) doesn't lose it.
const DRAFT = 'chess-coach.feedback-draft'

function draft(): string {
  try {
    return localStorage.getItem(DRAFT) ?? ''
  } catch {
    return ''
  }
}

function keepDraft(text: string) {
  try {
    if (text) localStorage.setItem(DRAFT, text)
    else localStorage.removeItem(DRAFT)
  } catch {
    // it lasts as long as the page does, then
  }
}

/** Where someone using the coach writes to whoever looks after it, and reads what was said back. */
export default function FeedbackPage() {
  const [notes, setNotes] = useState<Note[] | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [text, setText] = useState(draft)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [sent, setSent] = useState(false)

  const load = () =>
    feedbackApi.notes().then(
      (found) => {
        setNotes(found)
        setFailed(null)
        answersSeen(found)
      },
      (e: unknown) => setFailed(e instanceof Error ? e.message : "The notes couldn't be read."),
    )
  useEffect(() => {
    void load()
  }, [])

  const write = (now: string) => {
    setText(now)
    keepDraft(now)
    setSent(false)
  }
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true)
    setProblem(null)
    try {
      const note = await feedbackApi.send(text, trail())
      setNotes((before) => [note, ...(before ?? [])])
      setText('')
      keepDraft('')
      setSent(true)
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That didn't go through. Try again.")
    }
    setBusy(false)
  }

  return (
    <Page
      title="Feedback" back={{ to: '/settings', label: 'Settings' }}
      intro="Something that didn't work, something awkward on your phone, an opening you'd like added: write it here. It goes to the person who looks after this copy of the coach."
    >
      <form className="card feedback-form" onSubmit={send}>
        <label htmlFor="feedback-text">Your note</label>
        <textarea
          id="feedback-text" rows={5} maxLength={LONGEST} value={text} onChange={(e) => write(e.target.value)}
          placeholder="What happened, or what would be better?"
        />
        <p className="muted feedback-small">
          Sent with it: your name, the pages you were just on, and what kind of phone or computer this is. That helps
          to find the problem.
        </p>
        {problem && <p className="feedback-problem" role="alert">{problem}</p>}
        <div className="feedback-send">
          <Button variant="primary" type="submit" disabled={busy || !text.trim()}>{busy ? 'Sending…' : 'Send'}</Button>
          {sent && <span className="feedback-thanks" role="status">Sent. Thank you.</span>}
        </div>
      </form>
      <Section title="Your notes">
        {notes === null ? (
          failed ? <Failed error={failed} onRetry={() => void load()} /> : <Loading />
        ) : notes.length === 0 ? (
          <p className="muted">Nothing sent yet. An answer to a note shows here, under it.</p>
        ) : (
          <ul className="feedback-notes">
            {notes.map((note) => (
              <li key={note.id} className="card">
                <p className="muted feedback-small">{day(note.at)}{note.answer ? '' : ' · sent, not answered yet'}</p>
                <p className="feedback-text">{note.text}</p>
                {note.answer && (
                  <Callout tone="good" title={`Answer, ${day(note.answer.at)}`}>
                    <p className="feedback-text">{note.answer.text}</p>
                  </Callout>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </Page>
  )
}
