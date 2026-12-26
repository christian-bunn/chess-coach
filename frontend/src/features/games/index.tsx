import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from 'react'
import { useRoute } from '../../router'
import { Button, Callout, Empty, Failed, Loading, Page } from '../../ui'
import { AnalyseTabs } from '../analyse/AnalyseTabs'
import { SOURCES, games as api, type GameSummary, type Site } from './api'
import { GameList } from './GameList'
import { GamePage } from './GamePage'
import './games.css'
import { ImportGames } from './ImportGames'
import { lastSpeeds } from './lastSpeeds'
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

  const accounts = Object.entries(queue.queue?.accounts ?? {}).filter(([, name]) => name) as [Site, string][]
  const [fetching, setFetching] = useState(false)
  const [news, setNews] = useState<{ added: number; lines: string[]; failed: boolean } | null>(null)
  /** The latest games of every account used before. One that doesn't answer doesn't keep the others from coming in. */
  const fetchNew = async () => {
    setFetching(true)
    setNews(null)
    const found = { added: 0, lines: [] as string[], failed: false }
    for (const [site, name] of accounts) {
      try {
        const { added, text } = await api.importFrom(site, name, 50, lastSpeeds())
        found.added += added
        found.lines.push(`${SOURCES[site]}: ${text}`)
      } catch (e) {
        found.failed = true
        found.lines.push(`${SOURCES[site]}: ${(e as Error).message}`)
      }
    }
    setFetching(false)
    setNews(found)
    refresh()
    void queue.refresh()
  }

  const importing = <Button variant="primary" icon="download" to="/analyse/games/import">Bring in games</Button>
  return (
    <Page title="Your games" actions={<><AnalyseTabs at="games" />{games && games.length > 0 && (
        <>
          {accounts.length > 0 && (
            <Button
              icon="refresh" disabled={fetching} onClick={() => void fetchNew()}
              title={`Asks for the latest games of ${accounts.map(([site, name]) => `${name} on ${SOURCES[site]}`).join(' and ')}`}
            >
              {fetching ? 'Getting them…' : 'Get my new games'}
            </Button>
          )}
          {importing}
        </>
      )}</>}>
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
          {news && (
            <Callout tone={news.failed ? 'bad' : news.added > 0 ? 'good' : 'info'} title={news.added > 0 ? 'They’re in' : news.failed ? "That didn't work" : 'Nothing new'}>
              {news.lines.map((line) => <p key={line}>{line}</p>)}
            </Callout>
          )}
          <QueueCard {...queue} />
          <GameList games={games} drawnTo={left.current.top} />
        </div>
      )}
    </Page>
  )
}
