import { request } from '../../api'
import { screenFacts } from '../../ui/screen'

/** A note to whoever looks after this copy of the coach, and what they said back (backend/app/feedback.py). */
export interface Note {
  id: number
  at: string
  text: string
  answer: { at: string; text: string } | null
}

export const LONGEST = 2000

export const feedbackApi = {
  /** The newest first. */
  notes: () => request<{ notes: Note[] }>('/feedback').then((r) => r.notes),
  send: (text: string, pages: string[]) =>
    // With the screen as the browser reports it: when something looks wrong on a phone, that's what says why.
    request<Note>('/feedback', { text, pages, screen: screenFacts() }),
}

// When the latest answer this browser has shown was written, so that Home can say when there's a newer one.
const SEEN = 'chess-coach.feedback-seen'

function latestAnswer(notes: Note[]): string {
  return notes.reduce((latest, n) => (n.answer && n.answer.at > latest ? n.answer.at : latest), '')
}

export function hasNewAnswer(notes: Note[]): boolean {
  try {
    return latestAnswer(notes) > (localStorage.getItem(SEEN) ?? '')
  } catch {
    return false // nowhere to remember it was read, so it would never stop saying so
  }
}

export function answersSeen(notes: Note[]) {
  try {
    const latest = latestAnswer(notes)
    if (latest) localStorage.setItem(SEEN, latest)
  } catch {
    // not remembered, then
  }
}

export const day = (at: string) => new Date(at).toLocaleDateString('en-AU', { day: 'numeric', month: 'long' })
