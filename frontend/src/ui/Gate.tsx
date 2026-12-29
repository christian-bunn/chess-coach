import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { LOCKED } from '../api'
import { Button } from './index'

/** What a copy of the coach on a server says about getting in (backend/app/access.py). On your own computer nothing
 * is required. */
export interface Access {
  required: boolean
  /** More than one person uses this copy, each by name. */
  people: boolean
  signed_in: boolean
  /** Who this browser is signed in as, where people have names. */
  name: string | null
}

/** Whether this copy asks for a passcode. Null if it couldn't be asked: the coach isn't answering, which the app has
 * its own way of saying. */
export async function askAccess(): Promise<Access | null> {
  try {
    const response = await fetch('/api/access')
    if (!response.ok) return null
    last = (await response.json()) as Access
    return last
  } catch {
    return null
  }
}

let last: Access | null = null

/** What this copy said the last time it was asked. The app is drawn only once it has been (Gate, below), so the
 * parts of it that are for a server copy alone can read this without asking again. */
export const lastAccess = (): Access | null => last

// Who last signed in on this browser. The app keeps some things in the browser itself (a half-played game, saved
// analysis boards, the last list looked at), and those are one person's.
const PERSON = 'chess-coach.person'
// What belongs to the phone or computer, whoever is using it: how the app looks and sounds.
const THE_BROWSERS_OWN = ['chess-coach.prefs', 'chess-coach.sounds', 'chess-coach.volume', 'chess-coach.home-screen-tip', PERSON]

function lastPerson(): string {
  try {
    return localStorage.getItem(PERSON) ?? ''
  } catch {
    return ''
  }
}

/** Note who has signed in. If it's someone other than last time, what the browser kept for the one before is put
 * away: their half-played game mustn't turn up in this person's coach. */
function nowItIs(name: string | null) {
  if (!name) return
  try {
    const before = localStorage.getItem(PERSON)
    if (before !== null && before !== name) {
      for (const key of Object.keys(localStorage)) {
        if (key.startsWith('chess-coach.') && !THE_BROWSERS_OWN.includes(key)) localStorage.removeItem(key)
      }
      sessionStorage.clear()
    }
    localStorage.setItem(PERSON, name)
  } catch {
    // nowhere to keep it: nothing was kept for anyone, then
  }
}

/** The app, or, for a copy on a server that hasn't been given its passcode in this browser, the place to type it.
 * It asks before anything is drawn, so the app never shows half-open; and if a sign-in runs out while the app is in
 * use (any request answered 401), the passcode is asked for again. */
export function Gate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<'asking' | 'open' | 'locked'>('asking')
  const [people, setPeople] = useState(false)
  useEffect(() => {
    let current = true
    const ask = () => askAccess().then((access) => {
      if (!current) return
      setPeople(!!access?.people)
      setState(access?.required && !access.signed_in ? 'locked' : 'open')
    })
    void ask()
    // Shut out half way through: asked again, since it may be that the copy now wants a name too.
    const lock = () => void ask()
    window.addEventListener(LOCKED, lock)
    return () => {
      current = false
      window.removeEventListener(LOCKED, lock)
    }
  }, [])
  if (state === 'asking') return null
  return state === 'locked' ? <SignIn people={people} /> : <>{children}</>
}

function SignIn({ people }: { people: boolean }) {
  const [name, setName] = useState(lastPerson)
  const [passcode, setPasscode] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  // A name nobody has used here: asked about before it's taken on, in case it's a slip of the keyboard.
  const [unknown, setUnknown] = useState<string | null>(null)
  const ready = passcode.trim() !== '' && (!people || name.trim() !== '')

  const send = async (asNew: boolean) => {
    if (!ready || busy) return
    setBusy(true)
    setProblem(null)
    try {
      const response = await fetch('/api/signin', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ passcode, name: people ? name : '', new: asNew }),
      })
      const said = (await response.json().catch(() => null)) as { detail?: unknown; unknown?: unknown; name?: unknown } | null
      if (response.ok) {
        nowItIs(typeof said?.name === 'string' ? said.name : null)
        // From the start, signed in: everything the app asked for while it was shut is asked for again.
        window.location.reload()
        return
      }
      if (response.status === 404 && typeof said?.unknown === 'string') setUnknown(said.unknown)
      else {
        setUnknown(null)
        setProblem(typeof said?.detail === 'string' ? said.detail : "That didn't go through. Try again.")
      }
    } catch {
      setProblem("The coach isn't answering just now. Try again in a moment.")
    }
    setBusy(false)
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    void send(false)
  }

  return (
    <main className="signin">
      <form className="card signin-card" onSubmit={submit}>
        <svg viewBox="0 0 32 32" className="logo" aria-hidden>
          <rect width="32" height="32" rx="8" className="logo-back" />
          <path className="logo-knight" d="M9.500 25.500h13.800c.3-6.200-.2-9.700-1.800-12.600-1.700-3.100-4.500-4.800-7.900-5.100l-.4-2.300-2.400 2.900c-1.900 1.200-2.700 3-3.600 5.300l-1.500 3.200c-.4 1 .1 1.900 1 2.300l1.300.5c.7.3 1.400.1 1.900-.4l1.700-1.600 2.600-.3c-.4 3-3.500 4.200-4.700 8.100z" />
          <circle cx="13.600" cy="12.300" r="1" className="logo-back" />
        </svg>
        <h1>Chess Coach</h1>
        {unknown === null ? (
          <>
            <p className="muted">
              {people
                ? 'This copy is private. Type your name and the passcode you were given. Your name is how the coach knows which progress is yours.'
                : 'This copy is private. Type the passcode you were given, and this phone or computer will remember it.'}
            </p>
            {people && (
              <>
                <label htmlFor="signin-name">Your name</label>
                <input
                  id="signin-name" type="text" value={name} onChange={(e) => setName(e.target.value)} maxLength={20}
                  autoComplete="username" autoCapitalize="words" autoCorrect="off" spellCheck={false} autoFocus={name === ''}
                />
              </>
            )}
            <label htmlFor="signin-passcode">Passcode</label>
            <input
              id="signin-passcode" type="password" value={passcode} onChange={(e) => setPasscode(e.target.value)}
              autoComplete="current-password" autoCapitalize="off" autoCorrect="off" spellCheck={false}
              autoFocus={!people || name !== ''}
            />
            {problem && <p className="signin-problem" role="alert">{problem}</p>}
            <Button variant="primary" size="large" type="submit" disabled={busy || !ready}>{busy ? 'Opening…' : 'Open'}</Button>
          </>
        ) : (
          <>
            <p role="status">
              Nobody called <strong>{unknown}</strong> has used this copy yet. If that's you and you're new here, start
              now. If you've been here before, go back and check the spelling: your progress is under the name you
              first typed.
            </p>
            {problem && <p className="signin-problem" role="alert">{problem}</p>}
            <Button variant="primary" size="large" disabled={busy} onClick={() => void send(true)}>
              {busy ? 'Opening…' : `Start as ${unknown}`}
            </Button>
            <Button disabled={busy} onClick={() => setUnknown(null)}>Go back</Button>
          </>
        )}
      </form>
    </main>
  )
}
