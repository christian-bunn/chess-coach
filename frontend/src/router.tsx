import { useMemo, useSyncExternalStore, type AnchorHTMLAttributes } from 'react'

/** Where the app is: "#/learn/courses/ponziani?line=3" is parts ["learn", "courses", "ponziani"] and a query. The
 * address lives after the #, so a reload or the back button lands on the same page with no help from the server. */
export interface Route {
  path: string
  parts: string[]
  query: URLSearchParams
}

const read = () => window.location.hash.replace(/^#/, '') || '/'

function decode(part: string): string {
  try {
    return decodeURIComponent(part)
  } catch {
    return part // not something this app wrote; as it is will do
  }
}

export function parseRoute(raw: string): Route {
  const [path, search = ''] = raw.split('?')
  const parts = path.split('/').filter(Boolean).map(decode)
  return { path: `/${parts.join('/')}`, parts, query: new URLSearchParams(search) }
}

function subscribe(changed: () => void) {
  window.addEventListener('hashchange', changed)
  return () => window.removeEventListener('hashchange', changed)
}

export function useRoute(): Route {
  const raw = useSyncExternalStore(subscribe, read)
  return useMemo(() => parseRoute(raw), [raw])
}

/** Go to a page. With `replace`, the back button skips the page being left. */
export function navigate(to: string, { replace = false } = {}) {
  if (read() === to) return
  if (replace) {
    // The entry keeps what it knew about itself (how far down it was scrolled: ui/scroll.ts).
    window.history.replaceState(window.history.state, '', `#${to}`)
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  } else {
    window.location.hash = to
  }
}

/** A link to a page in the app: `to` is an address such as "/tactics/theme/fork". */
export function Link({ to, ...rest }: { to: string } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
  return <a href={`#${to}`} {...rest} />
}
