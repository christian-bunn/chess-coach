import { useState } from 'react'
import { squaresOf } from '../../board/game'
import { Button, Card, Empty, Failed, Loading, Page, Section } from '../../ui'
import '../endgames/endgames.css'
import { useFetched } from '../endgames/parts'
import { MiniBoard } from '../tactics/MiniBoard'
import '../tactics/tactics.css'
import { useKeys } from '../tactics/useKeys'
import { safe, type Done, type Summary, type Tally } from './api'
import { Asked } from './Asked'
import { forgetDone, keep, keepDone, recall, recallDone, type Kept } from './kept'
import { Round } from './Round'
import './safe.css'

const BACK = { to: '/tactics', label: 'Tactics' }

/** /tactics/safe: a move from one of the student's games at a time, to judge before it's played. */
export default function SafePage() {
  const [round, setRound] = useState<{ kept: Kept; key: number } | null>(() => {
    const kept = recallDone() ? null : recall()
    return kept && { kept, key: 0 }
  })
  const [done, setDone] = useState<Done | null>(recallDone)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const start = () => {
    if (starting) return
    setStarting(true)
    setError(null)
    safe.start().then(
      ({ ids }) => {
        setStarting(false)
        setDone(null)
        forgetDone()
        if (ids.length === 0) return // the first page says what's needed
        const kept: Kept = { ids, at: 0, answers: [], seconds: 0 }
        keep(kept)
        setRound({ kept, key: Date.now() })
      },
      (e: Error) => {
        setStarting(false)
        setError(e.message)
      },
    )
  }
  if (round) {
    return (
      <Round
        key={round.key} kept={round.kept}
        onDone={(tally) => {
          keepDone(tally)
          setDone(tally)
          setRound(null)
        }}
        onLeave={() => {
          keep(null)
          setRound(null)
        }}
      />
    )
  }
  const ways = { onStart: start, starting, error }
  return done ? <Results done={done} {...ways} /> : <Start {...ways} />
}

interface Ways { onStart: () => void; starting: boolean; error: string | null }

function Start({ onStart, starting, error }: Ways) {
  const { value: found, error: failed, again } = useFetched(safe.overview)
  useKeys(found?.enough === true && !starting, onStart, { scrolls: true })
  return (
    <Page
      title="Safe or not?" back={BACK}
      intro="Moves you played in your own games, shown just before you play them. For each one, say whether it’s safe or loses something."
    >
      {failed && <Failed error={failed} onRetry={again} />}
      {!found && !failed && <Loading />}
      {found && !found.enough && (
        <Empty icon="search" title="Not enough moves yet" action={<Button icon="search" to="/analyse/games">Your games</Button>}>
          This needs a few moves from your games that were clearly safe, and a few that clearly lost something. Play some
          games here or bring some in. They’re analysed in the background, and the moves show up here by themselves.
          Coached games count too.
        </Empty>
      )}
      {found?.enough && (
        <div className="tactics-finished">
          <h2>{waiting(found)}</h2>
          <ul className="tactics-spot">
            <li>A round is up to ten moves. Some are safe and some aren’t, in no particular order.</li>
            <li>Before you answer, look at every check and capture your opponent would have.</li>
            <li>The ones you get wrong come back another day.</li>
          </ul>
          {found.last && <p className="muted">Last round: {found.last.right} of {found.last.of} right. {split(found.last)}</p>}
          <div className="tactics-buttons">
            <Button variant="primary" size="large" icon="start" onClick={onStart} disabled={starting}>{starting ? 'Getting the moves…' : 'Start'}</Button>
          </div>
          {error && <Failed error={error} onRetry={onStart} />}
        </div>
      )}
    </Page>
  )
}

function waiting({ ready, due }: Summary): string {
  if (ready === 0) return 'You’ve seen them all, so this round goes over them again'
  const moves = `${ready} ${ready === 1 ? 'move' : 'moves'} ready to ask`
  return due ? `${moves}, ${due} of them for another look` : moves
}

/** The two halves of a score: they're different mistakes. */
const split = ({ caught, unsafe, trusted, safe: sound }: Tally) =>
  [unsafe > 0 && `Unsafe moves you caught: ${caught} of ${unsafe}.`, sound > 0 && `Safe moves you trusted: ${trusted} of ${sound}.`]
    .filter(Boolean).join(' ')

function Results({ done, onStart, starting, error }: Ways & { done: Done }) {
  const [open, setOpen] = useState<number | null>(null)
  useKeys(!starting, open === null ? onStart : () => setOpen(null), { scrolls: open === null })
  const shown = open === null ? null : done.missed[open]
  if (shown) {
    return (
      <Asked
        question={shown.question} truth={shown.truth} right={false} back={BACK} meta="Another look"
        way={<Button variant="primary" size="large" icon="back" onClick={() => setOpen(null)}>Back to the results</Button>}
      />
    )
  }
  return (
    <Page title="Safe or not?" back={BACK}>
      <div className="tactics-finished">
        <p className="tactics-score"><strong>{done.right}</strong> of {done.of} right</p>
        <dl className="safe-split">
          {done.unsafe > 0 && <div><dt>Unsafe moves you caught</dt><dd>{done.caught} of {done.unsafe}</dd></div>}
          {done.safe > 0 && <div><dt>Safe moves you trusted</dt><dd>{done.trusted} of {done.safe}</dd></div>}
        </dl>
        <div className="tactics-buttons">
          <Button variant="primary" size="large" icon="refresh" onClick={onStart} disabled={starting}>{starting ? 'Getting the moves…' : 'Another round'}</Button>
          <Button size="large" to="/tactics">Back to Tactics</Button>
        </div>
        {error && <Failed error={error} onRetry={onStart} />}
      </div>
      {done.missed.length > 0 && (
        <Section title="Look at these again">
          <p className="muted">They come back in a later round, from tomorrow.</p>
          <div className="tactics-missed">
            {done.missed.map(({ question, truth }, i) => {
              const { from, to } = squaresOf(question.uci)
              return (
                <Card key={question.id} className="tactics-missed-one" onClick={() => setOpen(i)} label={`Look at ${question.label} again`}>
                  <MiniBoard fen={question.fen} side={question.color} mark={[from, to]} />
                  <span>
                    <strong>{question.label}</strong>
                    <span className="muted">{truth.safe ? 'It was safe' : 'It lost something'}</span>
                  </span>
                </Card>
              )
            })}
          </div>
        </Section>
      )}
    </Page>
  )
}
