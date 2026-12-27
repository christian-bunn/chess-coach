import { useMemo, useState } from 'react'
import type { Side } from '../../board/game'
import { Link } from '../../router'
import { Button, Empty, Failed, Loading, Page } from '../../ui'
import { AnalyseTabs } from '../analyse/AnalyseTabs'
import { useFetched } from '../endgames/parts'
import { SOURCES, day, games, type GameSummary } from '../games/api'
import { guess, type Best } from './api'
import { addressOf, nameOf, players, resultOf, scoreOf } from './words'

const PAGE = 40 // rows drawn at a time, so a long list opens at once
const IMPORT = '/analyse/games/import'

const both = () => Promise.all([games.list(), guess.scores()]).then(([list, { best }]) => ({
  // One that ended before a move was made has nothing to guess.
  list: list.filter((g) => g.moves > 0),
  best: new Map(best.map((b) => [`${b.game} ${b.side}`, b])),
}))

/** Which game to go through, and whose moves to guess. */
export function Choose() {
  const { value: found, error, again } = useFetched(both)
  return (
    <Page
      title="Guess the move"
      intro="Go through a game and guess one side’s moves before you see them. The engine compares each guess with the move that was played."
      actions={<><AnalyseTabs at="guess" /><Button icon="download" to={IMPORT}>Bring in games</Button></>}
    >
      {error && <Failed error={error} onRetry={again} />}
      {!found && !error && <Loading />}
      {found && (found.list.length === 0 ? (
        <Empty icon="layers" title="No games yet" action={<Button variant="primary" icon="download" to={IMPORT}>Bring in a game</Button>}>
          Games you finish here can be gone through, and so can any game you bring in as PGN: one of your own, or one by
          a player you’d like to learn from.
        </Empty>
      ) : <Games {...found} />)}
    </Page>
  )
}

function Games({ list, best }: { list: GameSummary[]; best: Map<string, Best> }) {
  const [text, setText] = useState('')
  const [drawn, setDrawn] = useState(PAGE)
  const some = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean)
    return list.filter((g) => words.every((w) => `${g.opponent} ${g.opening ?? ''}`.toLowerCase().includes(w)))
  }, [list, text])
  return (
    <div className="games">
      <p className="muted">
        Any game brought in as PGN can be used, a master’s as well as your own. <Link to={IMPORT}>Bring one in</Link>, and
        it shows up here.
      </p>
      <div className="games-filters">
        <input
          type="search" placeholder="Player or opening" aria-label="Find by player or opening" value={text}
          onChange={(e) => {
            setText(e.target.value)
            setDrawn(PAGE)
          }}
        />
        <span className="muted" role="status">{some.length} {some.length === 1 ? 'game' : 'games'}</span>
      </div>
      {some.length === 0 ? <Empty icon="search" title="No games like that">Try fewer words.</Empty> : (
        <ul className="games-list">
          {some.slice(0, drawn).map((g) => (
            <li key={g.id} className="guess-row">
              <div className="guess-game">
                <strong>{players(g)}</strong>
                <span className="muted">
                  {[resultOf(g), day(g.played_at), g.set_position ? 'From a set position' : g.opening, SOURCES[g.source]].filter(Boolean).join(' · ')}
                </span>
              </div>
              <div className="guess-sides">
                <SideButton game={g} side="white" best={best.get(`${g.id} white`)} />
                <SideButton game={g} side="black" best={best.get(`${g.id} black`)} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {some.length > drawn && <div><Button onClick={() => setDrawn((n) => n + PAGE)}>Show more</Button></div>}
    </div>
  )
}

function SideButton({ game, side, best }: { game: GameSummary; side: Side; best?: Best }) {
  return (
    <Link to={addressOf(game.id, side)} className="guess-side" aria-label={`Guess ${nameOf(side)}’s moves${best ? `. Your best is ${scoreOf(best)}` : ''}`}>
      <span><i className={`games-side ${side}`} /> {nameOf(side)}</span>
      {best && <small>Best {best.score} of {best.of}{!best.finished && <><br />stopped early</>}</small>}
    </Link>
  )
}
