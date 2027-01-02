import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from 'react'
import { Link, useRoute } from '../router'
import { Icon, type IconName } from './icons'
import { useTitle } from './title'

export { Icon, type IconName } from './icons'

type Variant = 'primary' | 'plain' | 'quiet' | 'danger'
interface ButtonLook {
  variant?: Variant
  size?: 'small' | 'medium' | 'large'
  icon?: IconName
  /** Goes to this page, so it's a link that looks like a button. */
  to?: string
}

/** The app's button. `primary` is the one thing to do next; use at most one in view. */
export function Button({
  variant = 'plain', size = 'medium', icon, to, className = '', children, ...rest
}: ButtonLook & ButtonHTMLAttributes<HTMLButtonElement>) {
  const look = `btn ${variant} ${size} ${children ? '' : 'icon-only'} ${className}`
  const inside = (
    <>
      {icon && <Icon name={icon} />}
      {children}
    </>
  )
  if (to !== undefined) {
    return (
      <Link to={to} className={look} title={rest.title} aria-label={rest['aria-label']}>
        {inside}
      </Link>
    )
  }
  return (
    <button type="button" className={look} {...rest}>
      {inside}
    </button>
  )
}

/** A page that isn't built around a board: a title, a line about it, and its content. */
export function Page({ title, intro, back, actions, children }: {
  title: ReactNode
  intro?: ReactNode
  back?: { to: string; label: string }
  actions?: ReactNode
  children: ReactNode
}) {
  useTitle(title)
  const { parts } = useRoute()
  // On a phone there's no bar above the page: its title is the top of the screen, with the way to Settings beside
  // it on the pages the tabs open (beside a wider screen's menu it isn't shown).
  const gear = !back && parts[0] !== 'settings'
  return (
    <div className="page">
      <header className={`page-head ${gear ? 'has-gear' : ''}`}>
        <div>
          {back && <BackLink {...back} />}
          <h1>{title}</h1>
          {intro && <p className="page-intro">{intro}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
        {gear && <Link to="/settings" className="page-gear" title="Settings" aria-label="Settings"><Icon name="gear" size={21} /></Link>}
      </header>
      {children}
    </div>
  )
}

export function BackLink({ to, label }: { to: string; label: string }) {
  return (
    <Link to={to} className="back-link">
      <Icon name="left" size="1em" /> <span>{label}</span>
    </Link>
  )
}

/** A group on a page, with its own heading. */
export function Section({ title, aside, children }: { title: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="section">
      <div className="section-head">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

/** A surface with something on it. With `to` or `onClick` the whole card is the link or button. */
export function Card({ to, onClick, className = '', style, children, label }: {
  to?: string
  onClick?: () => void
  className?: string
  style?: CSSProperties
  children: ReactNode
  label?: string
}) {
  const look = `card ${to || onClick ? 'pressable' : ''} ${className}`
  if (to) return <Link to={to} className={look} style={style} aria-label={label}>{children}</Link>
  if (onClick) return <button type="button" onClick={onClick} className={look} style={style} aria-label={label}>{children}</button>
  return <div className={look} style={style}>{children}</div>
}

/** Cards side by side, as many to a row as fit. With `rows`, on a phone they're one list on a single card instead:
 * for cards that are each a place to go. */
export function Grid({ min = 260, rows = false, children }: { min?: number; rows?: boolean; children: ReactNode }) {
  return <div className={`card-grid ${rows ? 'as-rows' : ''}`} style={{ '--min': `${min}px` } as CSSProperties}>{children}</div>
}

export function Stat({ label, value, note }: { label: ReactNode; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {note && <span className="stat-note">{note}</span>}
    </div>
  )
}

/** How much of something is done, 0 to 1. */
export function ProgressBar({ value, label, tone = 'accent' }: { value: number; label?: string; tone?: 'accent' | 'good' }) {
  const percent = Math.round(Math.max(0, Math.min(1, value)) * 100)
  return (
    <div className={`progress-bar ${tone}`} role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <span style={{ width: `${percent}%` }} />
    </div>
  )
}

/** The same as a ring, with something in the middle. */
export function Ring({ value, size = 64, children }: { value: number; size?: number; children?: ReactNode }) {
  const r = 27
  const round = 2 * Math.PI * r
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg viewBox="0 0 64 64" aria-hidden>
        <circle cx="32" cy="32" r={r} className="ring-track" />
        <circle
          cx="32" cy="32" r={r} className="ring-value" strokeDasharray={round}
          strokeDashoffset={round * (1 - Math.max(0, Math.min(1, value)))} transform="rotate(-90 32 32)"
        />
      </svg>
      <span>{children}</span>
    </div>
  )
}

/** One choice out of a few, side by side. */
export function Tabs<T extends string>({ options, value, onChange, label }: {
  options: { id: T; label: ReactNode }[]
  value: T
  onChange: (id: T) => void
  label: string
}) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" className={o.id === value ? 'active' : ''} aria-pressed={o.id === value} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Chip({ tone = 'plain', children }: { tone?: 'plain' | 'accent' | 'good' | 'bad' | 'info'; children: ReactNode }) {
  return <span className={`chip ${tone}`}>{children}</span>
}

/** Something worth stopping for: right, wrong, a tip. */
export function Callout({ tone = 'info', title, children }: { tone?: 'info' | 'good' | 'bad' | 'accent'; title?: ReactNode; children?: ReactNode }) {
  return (
    <div className={`callout ${tone}`} role="status">
      {title && <strong>{title}</strong>}
      {children && <div>{children}</div>}
    </div>
  )
}

/** Nothing here yet: what will be, and how to get it. */
export function Empty({ icon, title, children, action }: { icon: IconName; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <Icon name={icon} size={36} />
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

/** Something is on its way. Said in words where there's something particular to say; otherwise a few grey lines
 * where it will be, which only show if it takes a moment. */
export function Loading({ what }: { what?: string }) {
  if (what) return <p className="loading" role="status">{what}</p>
  return (
    <div className="loading lines" role="status" aria-label="Loading">
      <span /><span /><span />
    </div>
  )
}

/** Places to go, one under another on a single card. */
export function Rows({ label, children }: { label?: string; children: ReactNode }) {
  return <div className="rows" role="list" aria-label={label}>{children}</div>
}

/** One of them: a picture, what it is, a line about it, and on the right what's waiting there. With neither `to` nor
 * `onClick` it's only a line to read. */
export function Row({ to, onClick, icon, title, note, aside, className = '' }: {
  to?: string
  onClick?: () => void
  icon?: IconName
  title: ReactNode
  note?: ReactNode
  aside?: ReactNode
  className?: string
}) {
  const look = `row ${icon ? 'has-icon' : ''} ${className}`
  const inside = (
    <>
      {icon && <span className="row-icon"><Icon name={icon} size={22} /></span>}
      <span className="row-text">
        <strong>{title}</strong>
        {note && <span>{note}</span>}
      </span>
      {aside && <span className="row-aside">{aside}</span>}
      {(to || onClick) && <Icon name="right" size={15} className="row-go" />}
    </>
  )
  if (to) return <Link to={to} className={look} role="listitem">{inside}</Link>
  if (onClick) return <button type="button" onClick={onClick} className={look} role="listitem">{inside}</button>
  return <div className={look} role="listitem">{inside}</div>
}

/** It didn't work: what happened, and trying again. */
export function Failed({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <Callout tone="bad" title="That didn't work">
      <p>{error}</p>
      {onRetry && <Button size="small" icon="refresh" onClick={onRetry}>Try again</Button>}
    </Callout>
  )
}
