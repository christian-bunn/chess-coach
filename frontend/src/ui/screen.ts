// How much of the screen the app really has.
//
// The app is as tall as the screen (100dvh) and keeps clear of the phone's clock itself (env(safe-area-inset-top)).
// Some iPhones don't keep their side of that for an app opened from its Home Screen icon: iOS puts a bar of its own
// over the top, counts the parts of the page under its bars as not showing, and lets a page taller than what it
// counts be dragged up and down, though nothing on it scrolls.
//
// The page is on the screen all the same, from below the clock to the bottom edge. So the app keeps the height the
// page was laid out for and is held in place instead (data-held: it's fixed to the screen, and the page under it is
// empty, so there's nothing to drag it by). Where the phone has already kept the page below the clock and still
// says to leave room for it, the app is shorter by that room (--screen-h) and doesn't leave it a second time
// (--safe-top). Everywhere else nothing is set, and the styles' own 100dvh and env() stand.
//
// And an iPhone blurs a strip of its own just below the clock in an app opened from its icon, whatever the page
// does: anything of the app's that's there is smeared. So such an app starts a little lower, clear of it (STRIP).

/** What the browser says about the screen, in CSS pixels. */
export interface Measured {
  /** The page's window (innerHeight). */
  window: number
  /** What's showing of it (the visual viewport), or the window's height where the browser can't say. */
  showing: number
  /** How tall the page was laid out to be: what 100dvh comes to. 0 where the browser doesn't know the unit. */
  laid: number
  /** The room the page was told to leave for the clock, and for the bar at the bottom. */
  top: number
  bottom: number
  /** How far the page is zoomed in with two fingers (1: not at all). */
  zoom: number
  /** A text box has the keyboard up, which takes its room from what's showing. */
  typing: boolean
}

/** How the app should be fitted. */
export interface Fit {
  /** As tall as this, or null for as tall as it was laid out. */
  height: number | null
  /** Whether it leaves room for the clock itself. */
  ownTop: boolean
  /** The phone counts less as showing than the page was laid out for, so the page could be dragged by the
   * difference: the app is fixed in place, with nothing under it to drag. */
  held: boolean
  /** What the phone counts as showing, where that's less: a page that isn't the app (signing in) is as tall. */
  seen: number | null
}

const AS_LAID: Fit = { height: null, ownTop: true, held: false, seen: null }

/**
 * How the app should be fitted. Undefined: this isn't a moment to judge by (zoomed in, or the keyboard is up), so
 * whatever was decided last stays.
 */
export function fit(m: Measured): Fit | undefined {
  if (m.typing || Math.abs(m.zoom - 1) > 0.01) return undefined
  const seen = Math.min(m.window, m.showing)
  if (seen <= 0 || m.laid - seen <= 1) return AS_LAID
  // Short by the room for the clock or more: the page is already below the clock.
  const ownTop = !(m.top > 0 && seen <= m.laid - m.top + 1)
  return { height: ownTop ? null : m.laid - m.top, ownTop, held: true, seen }
}

/** How far below the clock an iPhone's own blur reaches. Measured on a screenshot from one: it ended between 26
 * and 34 points below the room for the clock. */
export const STRIP = 32

/**
 * How much further down the app starts, to be clear of that blur: all of it in an app opened from its Home Screen
 * icon, and nothing in a Safari tab, where Safari's own bar is up there. It doesn't go by what the phone says of
 * the room for the clock: one iOS puts the page under the clock and says how much to keep clear, another starts
 * the page below the clock and says there's nothing to keep clear, and the blur is the same distance below the
 * clock either way. Nor can a page tell an iOS that blurs from one that doesn't, so every one of them gets it.
 */
export function clearOf(fromIcon: boolean): number {
  return fromIcon ? STRIP : 0
}

/** Opened from its icon on an iPhone's or an iPad's Home Screen. Only they have this, and only then is it true. */
function fromIcon(): boolean {
  return (navigator as Navigator & { standalone?: boolean }).standalone === true
}

let probe: HTMLElement | null = null
/** An unseen box that's 100dvh tall with the room for the clock and the home bar as its padding: read, never shown. */
function measured(): Measured {
  if (!probe) {
    probe = document.createElement('div')
    probe.setAttribute('aria-hidden', 'true')
    probe.style.cssText =
      'position:fixed;top:0;left:0;width:0;height:100dvh;box-sizing:content-box;visibility:hidden;pointer-events:none;' +
      'padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)'
    document.documentElement.appendChild(probe)
  }
  const style = getComputedStyle(probe)
  const px = (value: string) => Number.parseFloat(value) || 0
  const view = window.visualViewport
  const held = document.activeElement
  return {
    window: window.innerHeight,
    showing: view?.height ?? window.innerHeight,
    laid: px(style.height),
    top: px(style.paddingTop),
    bottom: px(style.paddingBottom),
    zoom: view?.scale ?? 1,
    typing: held instanceof HTMLElement && (['INPUT', 'TEXTAREA'].includes(held.tagName) || held.isContentEditable),
  }
}

let fitted: Fit = AS_LAID
// How far the app has been moved down, clear of the phone's blur.
let lowered = 0
// How far the page itself has been moved since it opened. It should never move: this is for a note of feedback.
let moved = { least: 0, most: 0 }
// The screen as it was reported the last time it was judged: not while a keyboard was in the way.
let steady = ''

function refit() {
  const now = fit(measured())
  if (!now) return
  fitted = now
  lowered = clearOf(fromIcon())
  steady = facts()
  const root = document.documentElement
  const set = (name: string, value: string | null) => (value === null ? root.style.removeProperty(name) : root.style.setProperty(name, value))
  set('--screen-h', now.height === null ? null : `${now.height}px`)
  set('--seen-h', now.seen === null ? null : `${now.seen}px`)
  set('--safe-top', !now.ownTop ? `${lowered}px` : lowered ? `calc(env(safe-area-inset-top, 0px) + ${lowered}px)` : null)
  root.toggleAttribute('data-held', now.held)
  // Held, the page itself is never anywhere but at its top. A keyboard can leave it pushed aside when it closes.
  if (now.held && (window.scrollX || window.scrollY)) window.scrollTo(0, 0)
}

/** Fit the app to the screen now, and again whenever the screen changes. Called once, before anything is drawn. */
export function fitScreen() {
  refit()
  // A change is judged once it has settled: a keyboard on its way down passes through every height on the way.
  let waiting = 0
  const soon = () => {
    window.clearTimeout(waiting)
    waiting = window.setTimeout(refit, 200)
  }
  for (const kind of ['resize', 'orientationchange', 'pageshow', 'focusout'] as const) window.addEventListener(kind, soon)
  document.addEventListener('visibilitychange', soon)
  window.visualViewport?.addEventListener('resize', soon)
  window.addEventListener(
    'scroll',
    () => {
      moved = { least: Math.min(moved.least, window.scrollY), most: Math.max(moved.most, window.scrollY) }
    },
    { passive: true },
  )
  // An iPhone settles on its numbers a moment after an app opens.
  for (const wait of [300, 1200, 3000]) window.setTimeout(refit, wait)
}

function facts(): string {
  const m = measured()
  const whole = Math.round
  const view = window.visualViewport
  const app = fromIcon() || window.matchMedia('(display-mode: standalone)').matches
  return [
    `${window.innerWidth}x${whole(m.window)}`,
    `of ${window.screen.width}x${window.screen.height}`,
    `laid ${whole(m.laid)}`,
    `showing ${whole(m.showing)}@${whole(view?.offsetTop ?? 0)}`,
    `doc ${document.documentElement.clientHeight}/${document.documentElement.scrollHeight}`,
    `top ${whole(m.top)} bottom ${whole(m.bottom)}`,
    `at ${whole(window.scrollY)}`,
    app ? 'icon' : 'tab',
    `fit ${fitted.height === null ? 'as laid' : whole(fitted.height)}${fitted.ownTop ? '' : ' no top'}${fitted.held ? ' held' : ''}`,
    `lowered ${lowered}`,
  ].join(' ')
}

/** The screen as this browser reports it, in a line, to go with a note of feedback: when a page looks wrong on
 * somebody's phone, these are the numbers that say why. They're the ones from before the keyboard came up to write
 * the note, with how far the page has been moved since it opened. */
export function screenFacts(): string {
  return `${steady || facts()} moved ${Math.round(moved.least)}..${Math.round(moved.most)}`
}
