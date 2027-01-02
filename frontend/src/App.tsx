import { Component, Suspense, lazy, useEffect, useRef, useState, type CSSProperties, type ComponentType, type LazyExoticComponent, type ReactNode } from 'react'
import { SAVED, api } from './api'
import { visited } from './features/feedback/trail'
import { Link, useRoute } from './router'
import { useApp } from './state'
import { JustDone, TodayCount, useToday } from './today'
import { Button, Callout, Icon, Loading, type IconName } from './ui'
import { useScrollMemory } from './ui/scroll'
import { Shortcuts, showShortcuts } from './ui/Shortcuts'
import { setSection } from './ui/title'

type PageComponent = LazyExoticComponent<ComponentType>

/** Which page an address shows: the longest one here that it starts with. A page reads the rest of the address
 * itself (useRoute), so "/learn/courses/ponziani" is the courses page's business. */
const PAGES: Record<string, PageComponent> = {
  '/': lazy(() => import('./features/home')),
  '/play': lazy(() => import('./features/play')),
  '/tactics': lazy(() => import('./features/tactics')),
  '/tactics/mistakes': lazy(() => import('./features/mistakes')),
  '/tactics/finish': lazy(() => import('./features/finish')),
  '/tactics/safe': lazy(() => import('./features/safe')),
  '/tactics/spot': lazy(() => import('./features/spot')),
  '/learn': lazy(() => import('./features/learn')),
  '/learn/courses': lazy(() => import('./features/courses')),
  '/learn/endgames': lazy(() => import('./features/endgames')),
  '/learn/mates': lazy(() => import('./features/endgames/mates')),
  '/learn/basics': lazy(() => import('./features/lessons')),
  '/learn/vision': lazy(() => import('./features/lessons/vision')),
  '/learn/explorer': lazy(() => import('./features/explorer')),
  '/analyse': lazy(() => import('./features/analyse')),
  '/analyse/games': lazy(() => import('./features/games')),
  '/analyse/guess': lazy(() => import('./features/guess')),
  '/progress': lazy(() => import('./features/progress')),
  '/settings': lazy(() => import('./features/settings')),
  '/settings/feedback': lazy(() => import('./features/feedback')),
}

function pageFor(parts: string[]): { address: string; Page: PageComponent } {
  for (let n = parts.length; n > 0; n--) {
    const address = `/${parts.slice(0, n).join('/')}`
    if (PAGES[address]) return { address, Page: PAGES[address] }
  }
  return { address: '/', Page: PAGES['/'] }
}

// `opens`: where the link goes, where that isn't the section's own address.
const NAV: { to: string; label: string; icon: IconName; opens?: string }[] = [
  { to: '/', label: 'Home', icon: 'home' },
  // Play is for starting a game: it opens the choice of who to play. A game that's going is a button away from
  // there (Back to my game), and waits on Home too.
  { to: '/play', label: 'Play', icon: 'pawn', opens: '/play/new' },
  { to: '/tactics', label: 'Tactics', icon: 'target' },
  { to: '/learn', label: 'Learn', icon: 'book' },
  { to: '/analyse', label: 'Analyse', icon: 'search' },
  { to: '/progress', label: 'Progress', icon: 'chart' },
]

function Logo() {
  return (
    <svg viewBox="0 0 32 32" className="logo" aria-hidden>
      <rect width="32" height="32" rx="8" className="logo-back" />
      <path className="logo-knight" d="M9.500 25.500h13.800c.3-6.200-.2-9.700-1.800-12.600-1.700-3.100-4.500-4.800-7.900-5.100l-.4-2.300-2.400 2.900c-1.900 1.200-2.700 3-3.600 5.300l-1.500 3.200c-.4 1 .1 1.900 1 2.300l1.300.5c.7.3 1.400.1 1.900-.4l1.700-1.600 2.600-.3c-.4 3-3.500 4.200-4.700 8.100z" />
      <circle cx="13.600" cy="12.300" r="1" className="logo-back" />
    </svg>
  )
}

/** A page that can't be shown (its code didn't arrive because the coach was closed, or something in it went wrong)
 * says so in its own place. Without this, one page failing would take the menu and everything else with it. Going
 * to another page clears it. */
class Guard extends Component<{ at: string; children: ReactNode }, { failed: boolean; at: string }> {
  state = { failed: false, at: this.props.at }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  static getDerivedStateFromProps(props: { at: string }, state: { failed: boolean; at: string }) {
    return props.at === state.at ? null : { failed: false, at: props.at }
  }
  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="page">
        <Callout tone="bad" title="This page didn't open">
          <p>If the coach was closed or has just been updated, open it again and reload. Nothing you've done is lost.</p>
          <Button size="small" icon="refresh" onClick={() => window.location.reload()}>Reload</Button>
        </Callout>
      </div>
    )
  }
}

export default function App() {
  const { parts, path, query } = useRoute()
  const { offline, connection, mistakes, coach } = useApp()
  const { address, Page } = pageFor(parts)
  const section = `/${parts[0] ?? ''}`

  const today = useToday(connection)

  // How many course lines are due, for the number on Learn.
  const [linesDue, setLinesDue] = useState(0)
  useEffect(() => {
    const count = () => api.courses.list().then((all) => setLinesDue(all.reduce((n, c) => n + c.due, 0)), () => {})
    void count()
    window.addEventListener(SAVED, count)
    return () => window.removeEventListener(SAVED, count)
  }, [address, connection])

  // A page that opened while the coach wasn't answering has nothing on it, so it starts again when the coach is back.
  // One that was already in use is left alone: it has its own "try again", and what's on it (an answer not yet
  // saved, a score) mustn't be thrown away.
  const shownAt = useRef(0)
  const startAgain = useRef(false)
  const [fresh, setFresh] = useState(0)
  useEffect(() => {
    shownAt.current = Date.now()
  }, [address])
  useEffect(() => {
    if (offline) startAgain.current = Date.now() - shownAt.current < 5000
    else if (startAgain.current) {
      startAgain.current = false
      setFresh((n) => n + 1)
    }
  }, [offline])
  // A new page starts at the top; Back returns to where the page was left.
  useScrollMemory(`${path}?${query}`)
  // Where they've just been goes with a note of feedback, if they write one.
  useEffect(() => {
    const asked = query.toString()
    visited(asked ? `${path}?${asked}` : path)
  }, [path, query])
  // The browser's tab and history say where you are (the page adds its own name: ui/title.ts).
  useEffect(() => {
    setSection(section === '/settings' ? 'Settings' : (NAV.find((n) => n.to === section && n.to !== '/')?.label ?? ''))
  }, [section])

  const count: Record<string, number> = { '/tactics': mistakes.summary?.due ?? 0, '/learn': linesDue }
  const playing = coach.phase !== 'setup' && coach.phase !== 'over'
  /** Which tab is open, or -1 on a page that isn't under any of them (Settings). */
  const at = NAV.findIndex((n) => n.to === section)
  const links = NAV.map(({ to, label, icon, opens }) => (
    <Link key={to} to={opens ?? to} title={label} className={`nav-link ${section === to ? 'active' : ''}`} aria-current={section === to ? 'page' : undefined}>
      <Icon name={icon} size={22} />
      <span>{label}</span>
      {!!count[to] && <em title={`${count[to]} due`}>{count[to]}</em>}
      {/* Everywhere but on the game itself. */}
      {to === '/play' && playing && path !== '/play' && <i className="nav-live" title="You have a game going" />}
    </Link>
  ))
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <Link to="/" className="brand"><Logo /><span>Chess Coach</span></Link>
        {links}
        <div className="nav-gap" />
        {section !== '/' && <TodayCount plan={today.plan} />}
        <button type="button" className="nav-link" title="Keyboard shortcuts (?)" onClick={showShortcuts}>
          <Icon name="keys" size={22} />
          <span>Shortcuts</span>
        </button>
        <Link to="/settings" title="Settings" className={`nav-link ${section === '/settings' ? 'active' : ''}`} aria-current={section === '/settings' ? 'page' : undefined}>
          <Icon name="gear" size={22} />
          <span>Settings</span>
        </Link>
      </nav>
      <main className="content">
        {offline && (
          <div className="offline" role="status">
            <strong>Waiting for the coach</strong>
            <span>It's still starting, or it's been closed. If it's closed, open Chess Coach again; this page will carry on by itself.</span>
          </div>
        )}
        <Guard at={`${path} ${fresh}`}>
          <Suspense fallback={<Loading />}>
            <Page key={`${address} ${fresh}`} />
          </Suspense>
        </Guard>
      </main>
      {today.justDone && section !== '/' && <JustDone done={today.justDone} onClose={today.dismiss} />}
      {/* On a phone: the tabs float over the foot of the page, and a highlight slides to the one that's open. */}
      <nav className={`tabbar ${at < 0 ? 'nowhere' : ''}`} aria-label="Main" style={{ '--at': Math.max(at, 0), '--tabs': NAV.length } as CSSProperties}>
        {links}
      </nav>
      <Shortcuts />
    </div>
  )
}
