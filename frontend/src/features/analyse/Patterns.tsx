import { useEffect, useState } from 'react'
import { Link, navigate, useRoute } from '../../router'
import { Button, Callout, Card, Chip, Empty, Failed, Grid, Loading, Page, ProgressBar, Section, Stat } from '../../ui'
import { SOURCES, day, type Source } from '../games/api'
import { AnalyseTabs } from './AnalyseTabs'
import { fetchOverview, type Example, type Overview, type Results, type Weakness } from './api'

const SHOWN = 4
const PHASES = [{ id: 'opening', label: 'Opening' }, { id: 'middlegame', label: 'Middlegame' }, { id: 'endgame', label: 'Endgame' }] as const
const percent = (value: number | null) => (value === null ? '–' : `${Math.round(value)}%`)

const SPEEDS: Record<string, string> = { bullet: 'Bullet', blitz: 'Blitz', rapid: 'Rapid', classical: 'Classical', daily: 'Daily' }
const SINCE = [{ days: '30', label: 'Last 30 days' }, { days: '90', label: 'Last 3 months' }, { days: '365', label: 'Last year' }]
const UNNAMED = 'No named opening' // backend/app/insights.py, opening_family

/** The day `days` days ago, as "2026-10-24". */
const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10)

/** The list of games, narrowed down to some of them. */
function gamesAddress(narrow: { q?: string; as?: string; from?: string }) {
  const query = new URLSearchParams(Object.entries(narrow).filter(([, value]) => value))
  return `/analyse/games${query.size ? `?${query}` : ''}`
}

/** What the student's games say about their play: what to work on, worst first, and how they're doing. */
export function Patterns() {
  const [said, setSaid] = useState<Overview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const [tries, setTries] = useState(0)
  // Which games: in the address, so a reload or coming back from a game finds the same ones.
  const { query } = useRoute()
  const from = query.get('from') ?? ''
  const speed = query.get('speed') ?? ''
  const within = query.get('in') ?? ''
  const narrow = (name: string, value: string) => {
    const next = new URLSearchParams(query)
    if (value) next.set(name, value)
    else next.delete(name)
    navigate(`/analyse/patterns${next.size ? `?${next}` : ''}`, { replace: true })
  }
  useEffect(() => {
    const controller = new AbortController()
    setError(null)
    fetchOverview({ source: from, speed, since: Number(within) > 0 ? daysAgo(Number(within)) : '' }, controller.signal).then(setSaid, (e: Error) => {
      if (!controller.signal.aborted) setError(e.message)
    })
    return () => controller.abort()
  }, [from, speed, within, tries])

  const frame = (content: React.ReactNode) => (
    <Page title="What your games say" intro="The mistakes that keep coming back, and where to practise each one." actions={<AnalyseTabs at="patterns" />}>
      {content}
    </Page>
  )
  const filtered = from !== '' || speed !== '' || within !== ''
  const everything = filtered && <Button onClick={() => navigate('/analyse/patterns', { replace: true })}>Look at every game</Button>
  if (error) return frame(<><Failed error={error} onRetry={() => setTries((n) => n + 1)} />{everything}</>)
  if (!said) return frame(<Loading />)
  if (said.all_games === 0) {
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
  const { sources, speeds } = said.choices
  const filters = (
    <div className="games-filters">
      {(sources.length > 1 || from) && (
        <select value={from} onChange={(e) => narrow('from', e.target.value)} aria-label="Where the games are from">
          <option value="">From anywhere</option>
          {sources.map((s) => <option key={s} value={s}>{SOURCES[s as Source]}</option>)}
        </select>
      )}
      {(speeds.length > 1 || speed) && (
        <select value={speed} onChange={(e) => narrow('speed', e.target.value)} aria-label="How fast the games were">
          <option value="">Any speed</option>
          {speeds.map((s) => <option key={s} value={s}>{SPEEDS[s]}</option>)}
        </select>
      )}
      <select value={within} onChange={(e) => narrow('in', e.target.value)} aria-label="When the games were played">
        <option value="">Any time</option>
        {SINCE.map((s) => <option key={s.days} value={s.days}>{s.label}</option>)}
      </select>
    </div>
  )
  if (said.games === 0) {
    return frame(<>{filters}<Empty icon="search" title="No games like that" action={everything}>None of your reviewed games fit. Try fewer filters.</Empty></>)
  }
  const listed = all ? said.weaknesses : said.weaknesses.slice(0, SHOWN)
  return frame(
    <>
      {filters}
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
          <ColourCard name="As White" results={said.results.white} coached={said.coached} to={gamesAddress({ as: 'white', from })} />
          <ColourCard name="As Black" results={said.results.black} coached={said.coached} to={gamesAddress({ as: 'black', from })} />
        </Grid>
        {said.coached > 0 && (
          <p className="muted">
            {said.coached === 1 ? 'One game you played with the coach’s help isn’t' : `${said.coached} games you played with the coach’s help aren’t`}{' '}
            counted here or further down, because hints and take-backs change the result. The mistakes in{' '}
            {said.coached === 1 ? 'it' : 'them'} do count above.
          </p>
        )}
        {(said.set_positions ?? 0) > 0 && (
          <p className="muted">
            {said.set_positions === 1 ? 'One game that began from a set position isn’t' : `${said.set_positions} games that began from a set position aren’t`}{' '}
            counted in these results either: one side may have started well ahead.
          </p>
        )}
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

      {said.openings.length > 0 && <Openings openings={said.openings} from={from} />}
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
          <ExampleLink example={w.example} />
          {w.examples.length > 1 && (
            <details className="analyse-examples">
              <summary>See all {w.examples.length}</summary>
              <ul>
                {w.examples.map((e) => <li key={`${e.game} ${e.ply}`}><ExampleLink example={e} dated /></li>)}
              </ul>
            </details>
          )}
        </div>
        <Button variant={place === 1 ? 'primary' : 'plain'} icon={w.practice.startsWith('/play') ? 'pawn' : 'target'} to={w.practice}>
          {w.practice.startsWith('/play') ? 'Play a slower game' : 'Practise this'}
        </Button>
      </Card>
    </li>
  )
}

/** A mistake, and the way to it in its game. */
function ExampleLink({ example: e, dated = false }: { example: Example; dated?: boolean }) {
  return (
    <Link to={`/analyse/games/${e.game}?move=${e.ply}`} className="analyse-example">
      <strong>{e.move} against {e.opponent}{dated && e.played_at && <small className="muted"> {day(e.played_at)}</small>}</strong>
      <span>{e.text}</span>
    </Link>
  )
}

function ColourCard({ name, results: r, coached, to }: { name: string; results: Results; coached: number; to: string }) {
  return (
    <Card className="analyse-colour" to={r.games > 0 ? to : undefined}>
      <h3>{name}</h3>
      {r.games === 0 ? <p className="muted">{coached > 0 ? 'No games without the coach’s help yet.' : 'No games yet.'}</p> : (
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

function Openings({ openings, from }: { openings: Overview['openings']; from: string }) {
  const [all, setAll] = useState(false)
  return (
    <Section title="By opening">
      <Card className="analyse-openings">
        <table>
          <thead>
            <tr><th>Opening</th><th>Games</th><th>Record</th><th>Points</th><th>Accuracy</th><th title="Your accuracy over your first ten moves">First 10 moves</th></tr>
          </thead>
          <tbody>
            {(all ? openings : openings.slice(0, 8)).map((o) => (
              <tr key={o.name + o.color}>
                <th>
                  <i className={`games-side ${o.color}`} title={`You were ${o.color === 'white' ? 'White' : 'Black'}`} />{' '}
                  {o.name === UNNAMED ? o.name : <Link to={gamesAddress({ q: o.name, as: o.color, from })}>{o.name}</Link>}
                </th>
                <td>{o.games}</td>
                <td><Record results={o} /></td>
                <td>{percent(o.score)}</td>
                <td>{percent(o.accuracy)}</td>
                <td>{percent(o.opening_accuracy)}</td>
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
