import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { LOCKED } from '../api'
import { Button } from './index'

/** What a copy of the coach on a server says about getting in (backend/app/access.py). On your own computer nothing
 * is required. */
interface Access {
  required: boolean
  signed_in: boolean
}

/** Whether this copy asks for a passcode. Null if it couldn't be asked: the coach isn't answering, which the app has
 * its own way of saying. */
export async function askAccess(): Promise<Access | null> {
  try {
    const response = await fetch('/api/access')
    return response.ok ? ((await response.json()) as Access) : null
  } catch {
    return null
  }
}

/** The app, or, for a copy on a server that hasn't been given its passcode in this browser, the place to type it.
 * It asks before anything is drawn, so the app never shows half-open; and if a sign-in runs out while the app is in
 * use (any request answered 401), the passcode is asked for again. */
export function Gate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<'asking' | 'open' | 'locked'>('asking')
  useEffect(() => {
    let current = true
    void askAccess().then((access) => current && setState(access?.required && !access.signed_in ? 'locked' : 'open'))
    const lock = () => setState('locked')
    window.addEventListener(LOCKED, lock)
    return () => {
      current = false
      window.removeEventListener(LOCKED, lock)
    }
  }, [])
  if (state === 'asking') return null
  return state === 'locked' ? <SignIn /> : <>{children}</>
}

function SignIn() {
  const [passcode, setPasscode] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!passcode.trim() || busy) return
    setBusy(true)
    setProblem(null)
    try {
      const response = await fetch('/api/signin', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ passcode }),
      })
      if (response.ok) {
        // From the start, signed in: everything the app asked for while it was shut is asked for again.
        window.location.reload()
        return
      }
      const said = (await response.json().catch(() => null)) as { detail?: unknown } | null
      setProblem(typeof said?.detail === 'string' ? said.detail : "That didn't go through. Try again.")
    } catch {
      setProblem("The coach isn't answering just now. Try again in a moment.")
    }
    setBusy(false)
  }
  return (
    <main className="signin">
      <form className="card signin-card" onSubmit={(e) => void send(e)}>
        <svg viewBox="0 0 32 32" className="logo" aria-hidden>
          <rect width="32" height="32" rx="8" className="logo-back" />
          <path className="logo-knight" d="M9.500 25.500h13.800c.3-6.200-.2-9.700-1.800-12.600-1.700-3.100-4.500-4.800-7.900-5.100l-.4-2.300-2.400 2.900c-1.900 1.200-2.700 3-3.600 5.300l-1.500 3.200c-.4 1 .1 1.900 1 2.300l1.300.5c.7.3 1.400.1 1.900-.4l1.700-1.600 2.600-.3c-.4 3-3.500 4.200-4.700 8.100z" />
          <circle cx="13.600" cy="12.300" r="1" className="logo-back" />
        </svg>
        <h1>Chess Coach</h1>
        <p className="muted">This copy is private. Type the passcode you were given, and this phone or computer will remember it.</p>
        <label htmlFor="signin-passcode">Passcode</label>
        <input
          id="signin-passcode" type="password" value={passcode} onChange={(e) => setPasscode(e.target.value)}
          autoComplete="current-password" autoCapitalize="off" autoCorrect="off" spellCheck={false} autoFocus
        />
        {problem && <p className="signin-problem" role="alert">{problem}</p>}
        <Button variant="primary" size="large" type="submit" disabled={busy || !passcode.trim()}>{busy ? 'Opening…' : 'Open'}</Button>
      </form>
    </main>
  )
}
