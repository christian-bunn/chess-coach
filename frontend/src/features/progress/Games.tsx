import { useEffect, useState } from 'react'
import { Link } from '../../router'
import { Button, Card, Icon, Section } from '../../ui'
import { homeApi, type GamesSay } from '../home/api'

const PHASES = [['opening', 'Opening'], ['middlegame', 'Middlegame'], ['endgame', 'Endgame']] as const
const MOST = 3

/** The short version of what Analyse found in the student's games. Nothing at all until there's something to say. */
export function Games() {
  const [say, setSay] = useState<GamesSay | null>(null)
  useEffect(() => {
    homeApi.gamesSay().then(setSay, () => {}) // the rest of the page does without it
  }, [])

  if (!say?.games) return null
  const weaknesses = say.weaknesses.slice(0, MOST)
  const { phases, text } = say.phases
  return (
    <Section title="What your games say" aside={<Link to="/analyse/patterns" className="progress-more">All of it <Icon name="right" size="1em" /></Link>}>
      <Card className="progress-games">
        <div>
          <h3>Worth working on</h3>
          {weaknesses.length === 0 ? (
            <p className="muted">Nothing has gone wrong twice yet, so there's no pattern to show.</p>
          ) : (
            <ol>
              {weaknesses.map((w) => (
                <li key={w.id}>
                  <span>
                    <strong>{w.title}</strong>
                    <span className="muted">{w.text}</span>
                  </span>
                  <Button size="small" to={w.practice} aria-label={`Practise: ${w.title}`}>Practise</Button>
                </li>
              ))}
            </ol>
          )}
        </div>
        <div>
          <h3>Accuracy by part of the game</h3>
          <dl>
            {PHASES.map(([id, name]) => {
              const { accuracy } = phases[id]
              return (
                <div key={id}>
                  <dt>{name}</dt>
                  <dd>
                    <span className="progress-phase"><i style={{ width: `${accuracy ?? 0}%` }} /></span>
                    <span>{accuracy === null ? '–' : `${Math.round(accuracy)}%`}</span>
                  </dd>
                </div>
              )
            })}
          </dl>
          {!say.note && <p className="muted progress-note">{text}</p>}
        </div>
        {say.note && <p className="muted progress-note">{say.note}</p>}
      </Card>
    </Section>
  )
}
