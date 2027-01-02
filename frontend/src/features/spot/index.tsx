import { useEffect, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import { navigate, useRoute } from '../../router'
import { BoardStage } from '../../board/BoardStage'
import { Button, Failed, Loading, Page } from '../../ui'
import { useKeys } from '../tactics/useKeys'
import '../tactics/tactics.css'
import '../analyse/analyse.css'
import { spot, type Round, type Summary } from './api'
import { Playing } from './Playing'
import { Results } from './Results'
import { BACK, HERE, TITLE } from './words'
import './spot.css'

/** Ten positions from real games. Some hold a tactic and some don't, and nothing says which. The round is kept by the
 * server; its id goes in the address, so a reload carries on and Back finds the results again. */
export default function SpotPage() {
  const { query } = useRoute()
  const wanted = query.get('round')
  const [round, setRound] = useState<Round | null | undefined>(undefined)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  // The last position's result is still being read when the round is done.
  const [reading, setReading] = useState(false)

  const load = () => {
    setError(null)
    Promise.all([spot.round(), spot.summary()]).then(
      ([round, summary]) => {
        setRound(round)
        setSummary(summary)
      },
      (e: Error) => setError(e.message),
    )
  }
  useEffect(load, [])

  const start = () => {
    if (starting) return
    setStarting(true)
    setError(null)
    spot.start().then(
      (round) => {
        setStarting(false)
        setReading(false)
        setRound(round)
        // They may have gone to another page while it was being made.
        if (here.current) navigate(`${HERE}?round=${round.id}`, { replace: true })
      },
      (e: Error) => {
        setStarting(false)
        setError(e.message)
      },
    )
  }
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => void (here.current = false)
  }, [])

  if (round === undefined) {
    return (
      <Page title={TITLE} back={BACK}>
        {error ? <Failed error={error} onRetry={load} /> : <Loading />}
      </Page>
    )
  }
  if (round && round.id === wanted) {
    if (round.done && !reading) return <Results round={round} onAgain={start} starting={starting} error={error} />
    return (
      <Playing
        key={round.id} round={round}
        onRound={(next) => {
          setReading(next.done)
          setRound(next)
        }}
        onDone={() => setReading(false)}
      />
    )
  }
  return <Ready summary={summary} going={round !== null && !round.done} onStart={start} starting={starting} error={error} />
}

const START = new Chess()

function Ready({ summary, going, onStart, starting, error }: {
  summary: Summary | null
  going: boolean
  onStart: () => void
  starting: boolean
  error: string | null
}) {
  useKeys(!starting, onStart)
  const last = summary?.last
  return (
    <BoardStage
      title={TITLE} back={BACK} taken={false} idle
      board={{ game: START, orientation: 'white', interactive: false, userColor: 'w', lastMove: null, badge: null, arrows: [], onMove: () => {} }}
    >
      <div className="tactics-panel tactics-start">
        <p className="tactics-what">A puzzle always has a winning move in it. A real game doesn’t tell you when there’s one to find.</p>
        <div className="tactics-start-card">
          <ul className="tactics-spot">
            <li>Ten positions from real games. About half of them hold a tactic.</li>
            <li>Say whether there’s something there, then play your move.</li>
            <li>If there’s something, find it. If there isn’t, any sound move will do.</li>
            <li>It doesn’t touch your tactics rating.</li>
          </ul>
          <div className="tactics-buttons">
            <Button variant="primary" size="large" icon="search" onClick={onStart} disabled={starting}>
              {starting ? 'Choosing the positions…' : going ? 'Carry on' : 'Start'}
            </Button>
          </div>
          {starting && !going && <p className="muted" role="status">The engine is making sure the quiet ones are quiet. The first round can take half a minute.</p>}
          {error && <Failed error={error} onRetry={onStart} />}
          {going && summary?.answered != null && <p className="muted">You’ve answered {summary.answered} of {summary.of} in this round.</p>}
          {last && <p className="muted">Your last round: {last.right} of {last.of} right.</p>}
        </div>
      </div>
    </BoardStage>
  )
}
