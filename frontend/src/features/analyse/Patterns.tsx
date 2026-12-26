import { useCallback, useEffect, useState } from 'react'
import { Link } from '../../router'
import { Button, Callout, Card, Chip, Empty, Failed, Grid, Loading, Page, ProgressBar, Section, Stat } from '../../ui'
import { AnalyseTabs } from './AnalyseTabs'
import { fetchOverview, type Overview, type Results, type Weakness } from './api'

const SHOWN = 4
const PHASES = [{ id: 'opening', label: 'Opening' }, { id: 'middlegame', label: 'Middlegame' }, { id: 'endgame', label: 'Endgame' }] as const
const percent = (value: number | null) => (value === null ? '–' : `${Math.round(value)}%`)

/** What the student's games say about their play: what to work on, worst first, and how they're doing. */
export function Patterns() {
  const [said, setSaid] = useState<Overview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const load = useCallback(() => {
    setError(null)
    fetchOverview().then(setSaid, (e: Error) => setError(e.message))
  }, [])
  useEffect(load, [load])

  const frame = (content: React.ReactNode) => (
    <Page title="What your games say" intro="The mistakes that keep coming back, and where to practise each one." actions={<AnalyseTabs at="patterns" />}>
      {content}
    </Page>
  )
  if (error) return frame(<Failed error={error} onRetry={load} />)
  if (!said) return frame(<Loading />)
  if (said.games === 0) {
    return frame(
      <Empty
        icon="chart" title="Nothing to go on yet"
        action={
          <div className="analyse-buttons">
            <Button variant="primary" icon="pawn" to="/play/new">Play a game</Button>
            <Button icon="download" to="/analyse/games/import">Bring in games</Button>
          </div>
        }
      >
        Your patterns show up here once a few games have been gone over. Play some, or bring in the ones you've played elsewhere.
      </Empty>,
    )
  }
  const listed = all ? said.weaknesses : said.weaknesses.slice(0, SHOWN)
  return frame(
    <>
      {said.note && <Callout tone="info" title="Early days">{said.note}</Callout>}
      <Section title="What to work on">
        {listed.length === 0 && <p className="muted">No mistake has come up twice. Keep playing, and we'll keep looking.</p>}
        <ol className="analyse-weaknesses">
          {listed.map((w, i) => <WeaknessCard key={w.id} weakness={w} place={i + 1} />)}
        </ol>
        {said.weaknesses.length > SHOWN && (
          <div className="analyse-buttons">
            <Button onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${said.weaknesses.length - SHOWN} more`}</Button>
          </div>
        )}
        {said.quiet > 0 && (
          <p className="muted">
            {said.quiet === 1 ? 'One more mistake' : `Another ${said.quiet} mistakes`} had no single cause we could point to on the board, so{' '}
            {said.quiet === 1 ? "it isn't" : "they aren't"} in the list.
          </p>
        )}
      </Section>

      <Section title="With each colour">
        <Grid min={300}>
          <ColourCard name="As White" results={said.results.white} />
          <ColourCard name="As Black" results={said.results.black} />
        </Grid>
        <p className="muted">{said.trend.text}</p>
      </Section>

      <Section title="Each part of the game">
        <Card className="analyse-phases">
          <p>{said.phases.text}</p>
          {PHASES.map(({ id, label }) => {
            const { accuracy, games } = said.phases.phases[id]
            return (
              <div key={id}>
                <span>{label}</span>
                <ProgressBar value={(accuracy ?? 0) / 100} label={`${label} accuracy`} />
                <span>{percent(accuracy)} <small className="muted">in {games} {games === 1 ? 'game' : 'games'}</small></span>
              </div>
            )
          })}
          {said.phases.weakest && (
            <p className="muted">The bars show accuracy, which looks kinder once a game is decided and there's little left to lose.</p>
          )}
        </Card>
      </Section>

      {said.openings.length > 0 && <Openings openings={said.openings} />}
    </>,
  )
}

function WeaknessCard({ weakness: w, place }: { weakness: Weakness; place: number }) {
  return (
    <li>
      <Card className="analyse-weakness">
        <span className="analyse-place" aria-hidden>{place}</span>
        <div>
          <h3>{w.title} {!w.certain && <Chip>Early sign</Chip>}</h3>
          <p>{w.text}</p>
          <p className="muted">{w.advice}</p>
          <Link to={`/analyse/games/${w.example.game}?move=${w.example.ply}`} className="analyse-example">
            <strong>{w.example.move} against {w.example.opponent}</strong>
            <span>{w.example.text}</span>
          </Link>
        </div>
        <Button variant={place === 1 ? 'primary' : 'plain'} icon={w.practice.startsWith('/play') ? 'pawn' : 'target'} to={w.practice}>
          {w.practice.startsWith('/play') ? 'Play a slower game' : 'Practise this'}
        </Button>
      </Card>
    </li>
  )
}

function ColourCard({ name, results: r }: { name: string; results: Results }) {
  return (
    <Card className="analyse-colour">
      <h3>{name}</h3>
      {r.games === 0 ? <p className="muted">No games yet.</p> : (
        <>
          <div className="analyse-stats">
            <Stat label="Points" value={percent(r.score)} />
            <Stat label="Accuracy" value={percent(r.accuracy)} />
          </div>
          <Record results={r} />
        </>
      )}
    </Card>
  )
}

/** Wins, draws and losses as one bar, and in words. */
function Record({ results: { wins, draws, losses } }: { results: Results }) {
  const parts = [['win', wins, 'won'], ['draw', draws, 'drawn'], ['loss', losses, 'lost']] as const
  return (
    <div className="analyse-record">
      <div aria-hidden>{parts.map(([id, n]) => n > 0 && <i key={id} className={id} style={{ flexGrow: n }} />)}</div>
      <small className="muted">{parts.map(([, n, word]) => `${n} ${word}`).join(', ')}</small>
    </div>
  )
}

function Openings({ openings }: { openings: Overview['openings'] }) {
  const [all, setAll] = useState(false)
  return (
    <Section title="By opening">
      <Card className="analyse-openings">
        <table>
          <thead>
            <tr><th>Opening</th><th>Games</th><th>Record</th><th>Points</th><th>Accuracy</th></tr>
          </thead>
          <tbody>
            {(all ? openings : openings.slice(0, 8)).map((o) => (
              <tr key={o.name + o.color}>
                <th>
                  <i className={`games-side ${o.color}`} title={`You were ${o.color === 'white' ? 'White' : 'Black'}`} /> {o.name}
                </th>
                <td>{o.games}</td>
                <td><Record results={o} /></td>
                <td>{percent(o.score)}</td>
                <td>{percent(o.accuracy)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {openings.some((o) => !o.certain) && (
          <p className="muted">A handful of games says little about an opening. It takes about 10 before the points mean much.</p>
        )}
        {openings.length > 8 && <Button size="small" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${openings.length}`}</Button>}
      </Card>
    </Section>
  )
}
