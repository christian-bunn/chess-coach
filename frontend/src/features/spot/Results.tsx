import { analyseAddress } from '../../board/links'
import { Button, Card, Failed, Icon, Page } from '../../ui'
import { MiniBoard } from '../tactics/MiniBoard'
import { useKeys } from '../tactics/useKeys'
import type { Result, Round } from './api'
import { BACK, TITLE } from './words'

/** The end of a round: the score, what was seen and what wasn't, and the positions to open again. */
export function Results({ round, onAgain, starting, error }: {
  round: Round
  onAgain: () => void
  starting: boolean
  error: string | null
}) {
  useKeys(!starting, onAgain, { scrolls: true })
  const { tally, results, recent } = round
  if (!tally) return null
  const { right, of, tactics, spotted, found, false_alarms: alarms } = tally
  const quiet = of - tactics
  return (
    <Page title={TITLE} back={BACK}>
      <div className="tactics-finished">
        <p className="tactics-score"><strong>{right}</strong> of {of} right</p>
        <p>
          There was a tactic in {tactics} of them. You said so for {spotted === tactics ? 'every one' : spotted || 'none'}
          {spotted > 0 && <>, and found the move in {found === spotted ? (found === 1 ? 'it' : 'all of those') : found || 'none'}</>}.
        </p>
        <p>
          There was nothing special in {quiet}. {alarms === 0
            ? 'You had no false alarms.'
            : `You had ${alarms} false ${alarms === 1 ? 'alarm' : 'alarms'}, where you said there was something.`}
        </p>
        {recent.length > 1 && <p className="muted">Lately: {recent.join(', ')}</p>}
        <div className="tactics-buttons">
          <Button variant="primary" size="large" icon="refresh" onClick={onAgain} disabled={starting}>
            {starting ? 'Choosing the positions…' : 'Another round'}
          </Button>
        </div>
        {error && <Failed error={error} onRetry={onAgain} />}
      </div>
      <h2>The positions in this round</h2>
      <div className="tactics-missed">{results.map((r) => <PositionCard key={r.number} result={r} />)}</div>
    </Page>
  )
}

/** Like PuzzleCard, but it opens the analysis board, with the solution or the real game's moves to step through: the
 * puzzle pages would record another go, and this drill leaves the puzzles' own record alone. */
function PositionCard({ result }: { result: Result }) {
  const { tactic, said, right, fen, side, solution, game } = result
  const what = tactic ? 'A tactic' : 'Nothing special'
  const how = right ? 'Right' : said !== tactic ? (said ? 'A false alarm' : 'You didn’t see it') : tactic ? 'Another move was better' : 'Your move wasn’t sound'
  return (
    <Card
      to={analyseAddress({ fen, moves: tactic ? solution : game?.moves, at: 0, side })} className="tactics-missed-one"
      label={`Position ${result.number}: ${what}. ${how}. Open it on the analysis board`}
    >
      <MiniBoard fen={fen} side={side} />
      <span>
        <strong><Icon name={right ? 'check' : 'cross'} className={`icon tactics-how ${right ? 'good' : 'bad'}`} /> {what}</strong>
        <span className="muted">{how}</span>
      </span>
    </Card>
  )
}
