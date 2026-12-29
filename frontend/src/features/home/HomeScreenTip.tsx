import { useState } from 'react'
import { Button, Callout } from '../../ui'

const KEY = 'chess-coach.home-screen-tip'

/** Whether this is Safari on an iPhone or iPad, with the page not yet opened from the Home Screen. Only Safari there
 * has `navigator.standalone` at all, and it's true once the page is opened from its icon. */
function inIphoneSafari(): boolean {
  return (navigator as Navigator & { standalone?: boolean }).standalone === false
}

function dismissed(): boolean {
  try {
    return localStorage.getItem(KEY) !== null
  } catch {
    return true // nowhere to remember it was closed, so it would never go away
  }
}

/** On an iPhone, in Safari: how to keep the coach on the Home Screen, where it opens full screen like an app. Shown
 * until it's closed, and never once it's been opened that way. */
export function HomeScreenTip() {
  const [shown, setShown] = useState(() => inIphoneSafari() && !dismissed())
  if (!shown) return null
  const close = () => {
    try {
      localStorage.setItem(KEY, 'closed')
    } catch {
      // closed for this visit, then
    }
    setShown(false)
  }
  return (
    <Callout tone="info" title="Keep it on your Home Screen">
      <p>
        Tap the Share button in Safari, then <strong>Add to Home Screen</strong>. It opens like an app from there: full
        screen, with more room for the board.
      </p>
      <Button size="small" onClick={close}>Got it</Button>
    </Callout>
  )
}
