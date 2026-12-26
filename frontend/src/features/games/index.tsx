import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from 'react'
import { useRoute } from '../../router'
import { Button, Empty, Failed, Loading, Page } from '../../ui'
import { AnalyseTabs } from '../analyse/AnalyseTabs'
import { games as api, type GameSummary } from './api'
import { GameList } from './GameList'
import { GamePage } from './GamePage'
import './games.css'
import { ImportGames } from './ImportGames'
import { QueueCard } from './QueueCard'
import { useQueue } from './useQueue'

/** The list as it was when a game was opened from it, so coming back lands in the same place. */
interface Left {
  games: GameSummary[] | null
  top: number
}
const page = () => document.querySelector('.content')

/** Every game the student has played here or brought in, each opening into its review. */
export default function GamesPage() {
  const { parts } = useRoute()
  const where = parts[2]
  const left = useRef<Left>({ games: null, top: 0 })
  useLayoutEffect(() => {
    if (where) page()?.scrollTo({ top: 0 })
  }, [where])
  if (where === 'import') return <ImportGames />
  if (where) return <GamePage key={where} id={where} />
  return <AllGames left={left} />
}

function AllGames({ left }: { left: MutableRefObject<Left> }) {
  const [games, setGames] = useState(left.current.games)
  const [error, setError] = useState<string | null>(null)
  const refresh = useCallback(() => {
    setError(null)
    api.list().then(setGames, (e: Error) => setError(e.message))
  }, [])
  useEffect(refresh, [refresh])
  useLayoutEffect(() => {
    page()?.scrollTo({ top: left.current.top })
  }, [left])
  const queue = useQueue(refresh)

  const importing = <Button variant="primary" icon="download" to="/analyse/games/import">Bring in games</Button>
  return (
    <Page title="Your games" actions={<><AnalyseTabs at="games" />{games && games.length > 0 && importing}</>}>
      {error && !games ? (
        <Failed error={error} onRetry={refresh} />
      ) : !games ? (
        <Loading />
      ) : games.length === 0 ? (
        <Empty icon="layers" title="No games yet" action={importing}>
          Games you finish here are kept, with a review of each. You can also bring in the ones you've played on Chess.com or Lichess,
          or from a PGN file.
        </Empty>
      ) : (
        <div
          className="games"
          onClickCapture={() => {
            left.current = { games, top: page()?.scrollTop ?? 0 }
          }}
        >
          <QueueCard {...queue} />
          <GameList games={games} drawnTo={left.current.top} />
        </div>
      )}
    </Page>
  )
}
