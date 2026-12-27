import { useEffect, useState } from 'react'
import { navigate, useRoute } from '../../router'
import { useApp } from '../../state'
import { Button, Card, Chip, Failed, Grid, Icon, Loading, Page, Section, Tabs, type IconName } from '../../ui'
import { finish, type DrillList } from '../finish/api'
import { safe, type Summary as SafeSummary } from '../safe/api'
import { spot, type Summary as SpotSummary } from '../spot/api'
import { tactics, type Overview, type ThemeRecord } from './api'
import { RatingPath } from './RatingPath'
import { Strength } from './Strength'
import { ThemeList } from './ThemeList'
import { useKeys } from './useKeys'

/** The way in to everything about tactics. */
export function Hub() {
  const { mistakes } = useApp()
  const [found, setFound] = useState<Overview | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Null while they aren't known. The page does without them if they can't be had.
  const [daily, setDaily] = useState<boolean | null>(null)
  const [toFinish, setToFinish] = useState<DrillList['summary'] | null>(null)
  const [toJudge, setToJudge] = useState<SafeSummary | null>(null)
  const [toSpot, setToSpot] = useState<SpotSummary | null>(null)
  const load = () => {
    setError(null)
    tactics.daily().then(({ done }) => setDaily(done), () => {})
    finish.list().then(({ summary }) => setToFinish(summary), () => {})
    safe.summary().then(setToJudge, () => {})
    spot.summary().then(setToSpot, () => {})
    tactics.overview().then(setFound, (e: Error) => setError(e.message))
  }
  useEffect(() => {
    load()
    mistakes.refresh()
  }, [])
  useKeys(found !== null, () => navigate('/tactics/rated'), { scrolls: true })

  const intro = 'Tactics are the short sequences of moves that win pieces and games. A few every day soon adds up.'
  if (!found) {
    return <Page title="Tactics" intro={intro}>{error ? <Failed error={error} onRetry={load} /> : <Loading />}</Page>
  }
  const all = found.groups.flatMap((g) => g.themes)
  const weak = found.weak.map((tag) => all.find((t) => t.tag === tag)!)
  const own = mistakes.summary
  return (
    <Page title="Tactics" intro={intro}>
      <div className="tactics-top">
        <Rating found={found} />
        <div className="tactics-ways">
          <Way
            to="/tactics/daily" icon="calendar" title="Puzzle of the day" text="One puzzle, new every day."
            note={daily === null ? null : daily ? 'Done today' : 'To do'} due={daily === false}
          />
          <Way to="/tactics/theme/mix?count=10" icon="layers" title="Warm-up: 10 mixed" text="A bit of everything, on the easy side." note={null} />
          <Way
            to="/tactics/survival" icon="heart" title="Survival" text="Harder and harder, until three misses."
            note={found.runs.survival.best === null ? null : `Best ${found.runs.survival.best}`}
          />
          <Way
            to="/tactics/sprint" icon="bolt" title="Sprint" text="As many as you can in three minutes."
            note={found.runs.sprint.best === null ? null : `Best ${found.runs.sprint.best}`}
          />
          <Way
            to="/tactics/mistakes" icon="target" title="Your own mistakes" text="Positions from your games, to get right this time."
            note={own?.due ? `${own.due} due` : own?.total ? `${own.total} saved` : null} due={!!own?.due}
          />
          <Way
            to="/tactics/finish" icon="flag" title="Finish it off" text="Games you were winning and didn’t win. Win them this time."
            note={toFinish?.due ? `${toFinish.due} due` : toFinish?.total ? `${toFinish.total} saved` : null} due={!!toFinish?.due}
          />
          <Way
            to="/tactics/safe" icon="shield" title="Safe or not?" text="Moves from your own games, just before you play them. Safe, or does it lose something?"
            note={!toJudge ? null : !toJudge.enough ? 'Needs more games' : toJudge.last ? `Last round ${toJudge.last.right} of ${toJudge.last.of}` : `${toJudge.ready} ready`}
          />
          <Way
            to="/tactics/spot" icon="question" title="Is there a tactic?" text="Ten positions. Some hold a tactic and some don’t, and nobody says which."
            note={!toSpot ? null : toSpot.answered !== null ? `${toSpot.answered} of ${toSpot.of} done` : toSpot.last ? `Last round ${toSpot.last.right} of ${toSpot.last.of}` : null}
            due={toSpot != null && toSpot.answered !== null}
          />
          {found.missed > 0 && (
            <Way
              to="/tactics/missed" icon="refresh" title="Puzzles you missed" text="They’ve come back for another try."
              note={`${found.missed} to do`} due
            />
          )}
        </div>
      </div>

      {weak.length > 0 && (
        <Section
          title="Worth practising"
          aside={weak.length > 1 && (
            <Button to={`/tactics/theme/mix?tags=${weak.map((t) => t.tag).join(',')}&count=10`} icon="layers">Mix my weak themes</Button>
          )}
        >
          <Grid min={290}>
            {weak.map((theme) => (
              <Card key={theme.tag} className="tactics-theme">
                <h3>{theme.name}</h3>
                <p className="muted">{theme.what}</p>
                <Strength theme={theme} own={found.rating} />
                <Button to={`/tactics/theme/${theme.tag}?count=10`} icon="start">10 puzzles</Button>
              </Card>
            ))}
          </Grid>
        </Section>
      )}

      <ThemeList found={found} />

      <Themes found={found} />

      <p className="muted tactics-credit">
        The {found.total.toLocaleString()} puzzles are from real games, out of the{' '}
        <a className="tactics-link" href="https://database.lichess.org/#puzzles" target="_blank" rel="noreferrer">Lichess puzzle database</a>, which is in the public domain.
      </p>
    </Page>
  )
}

function Rating({ found }: { found: Overview }) {
  const { today } = found
  return (
    <div className="card tactics-own">
      <div className="tactics-own-head">
        <div>
          <span className="muted">Your tactics rating</span>
          <strong className="tactics-big">{found.rated ? found.rating : 'Not yet'}</strong>
        </div>
        <p className="muted">
          {today.done > 0 ? <>{today.done} done today, {today.solved} at the first try</> : 'None done today'}
        </p>
      </div>
      {found.history.length > 1 ? (
        <RatingPath history={found.history} />
      ) : (
        <p className="muted tactics-first">
          Solve a few and you’ll get a rating. It moves in big steps to begin with, then settles as it gets to know you.
        </p>
      )}
      {found.rated && !found.settled && found.history.length > 1 && (
        <p className="muted">Still finding your level, so it moves in big steps for now.</p>
      )}
      <div className="tactics-buttons">
        <Button variant="primary" size="large" icon="start" to="/tactics/rated">Solve puzzles</Button>
        <Button size="large" to="/tactics/history">Puzzles you’ve done</Button>
      </div>
    </div>
  )
}

function Way({ to, icon, title, text, note, due = false }: {
  to: string
  icon: IconName
  title: string
  text: string
  note: string | null
  due?: boolean
}) {
  return (
    <Card to={to} className="tactics-way">
      <Icon name={icon} size={28} />
      <div>
        <h3>{title}</h3>
        <p className="muted">{text}</p>
      </div>
      {note && <Chip tone={due ? 'accent' : 'plain'}>{note}</Chip>}
    </Card>
  )
}

function Themes({ found }: { found: Overview }) {
  const { query } = useRoute()
  const group = found.groups.find((g) => g.id === query.get('group')) ?? found.groups[0]
  return (
    <Section title="Practise a theme">
      <Tabs
        label="Kinds of theme" value={group.id} options={found.groups.map((g) => ({ id: g.id, label: g.name }))}
        onChange={(id) => navigate(`/tactics?group=${id}`, { replace: true })}
      />
      <p className="muted">{group.about}</p>
      <Grid min={270}>
        {group.themes.filter((t) => t.puzzles > 0).map((theme) => <ThemeCard key={theme.tag} theme={theme} own={found.rating} />)}
      </Grid>
    </Section>
  )
}

function ThemeCard({ theme, own }: { theme: ThemeRecord; own: number }) {
  return (
    <Card to={`/tactics/theme/${theme.tag}`} className="tactics-theme">
      <h3>{theme.name}</h3>
      <p className="muted">{theme.what}</p>
      <Strength theme={theme} own={own} />
    </Card>
  )
}
