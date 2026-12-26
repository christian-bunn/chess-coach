import { useRoute } from '../../router'
import { History } from './History'
import { Hub } from './Hub'
import { Rated } from './Rated'
import { Run } from './Run'
import { Daily, Missed, PuzzleSet } from './Sets'
import { Theme } from './Theme'
import './tactics.css'

/** Everything under /tactics but the student's own mistakes, which are a feature of their own. */
export default function TacticsPage() {
  const { parts, query } = useRoute()
  const [, page, tag, step] = parts
  switch (page) {
    case 'rated':
      return <Rated />
    case 'theme':
      return tag ? <Theme tag={tag} playing={step === 'play'} /> : <Hub />
    case 'survival':
    case 'sprint':
      return <Run key={page} mode={page} />
    case 'missed':
      return <Missed />
    case 'daily':
      return <Daily />
    case 'history':
      return <History />
    case 'set':
      return <PuzzleSet ids={(query.get('ids') ?? '').split(',').filter(Boolean)} />
    default:
      return <Hub />
  }
}
