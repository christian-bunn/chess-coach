import { useRoute } from '../../router'
import { Button, Card, Failed, Grid, Loading, Page } from '../../ui'
import { endgames } from './api'
import './endgames.css'
import { SmallBoard, Standing, useFetched } from './parts'
import { PatternPage } from './Pattern'

/** /learn/mates: every checkmate pattern. /learn/mates/<pattern>: one of them. */
export default function MatesPage() {
  const { parts } = useRoute()
  return parts[2] ? <PatternPage key={parts[2]} id={parts[2]} /> : <Patterns />
}

function Patterns() {
  const { value, error, again } = useFetched(endgames.patterns)
  const next = value?.next ?? null
  return (
    <Page
      title="Checkmates"
      back={{ to: '/learn', label: 'Learn' }}
      intro="The patterns that finish games. Learn what each one looks like, solve it yourself, then find it in positions from real games."
      actions={next && (
        <Button variant="primary" size="large" to={`/learn/mates/${next.id}`}>
          {next.due ? 'Review' : value?.summary.tried ? 'Next' : 'Start'}: {next.title}
        </Button>
      )}
    >
      {error && <Failed error={error} onRetry={again} />}
      {!value && !error && <Loading />}
      {value && (
        <div className="endgames-mates"><Grid min={218}>
          {value.patterns.map((p) => (
            <Card key={p.id} to={`/learn/mates/${p.id}`} className={`endgames-mate-card ${next?.id === p.id ? 'next' : ''}`}>
              <SmallBoard fen={p.fen} side={p.side} marked={[p.last_move.slice(0, 2), p.last_move.slice(2, 4)]} />
              <strong>{p.name}</strong>
              {p.progress.attempts > 0 && <span className="endgames-chips"><Standing progress={p.progress} /></span>}
            </Card>
          ))}
        </Grid></div>
      )}
    </Page>
  )
}
