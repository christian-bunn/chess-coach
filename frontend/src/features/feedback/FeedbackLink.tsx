import { useEffect, useState } from 'react'
import { Link } from '../../router'
import { lastAccess } from '../../ui/Gate'
import './feedback.css'
import { feedbackApi, hasNewAnswer } from './notes'

/** On a copy of the coach that's on a server: the way to the page for writing to whoever looks after it, and word
 * of an answer that hasn't been read. On your own computer there's nobody else to write to, and this isn't shown. */
export function FeedbackLink() {
  const onServer = !!lastAccess()?.required
  const [answered, setAnswered] = useState(false)
  useEffect(() => {
    if (!onServer) return
    let current = true
    feedbackApi.notes().then((notes) => current && setAnswered(hasNewAnswer(notes)), () => {})
    return () => {
      current = false
    }
  }, [onServer])
  if (!onServer) return null
  return (
    <p className="feedback-link muted">
      {answered ? (
        <Link to="/settings/feedback"><strong>There's an answer to your note.</strong></Link>
      ) : (
        <>Something not working, or an idea for the coach? <Link to="/settings/feedback">Send a note</Link>.</>
      )}
    </p>
  )
}
