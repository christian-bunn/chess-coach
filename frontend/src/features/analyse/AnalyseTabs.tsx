import { navigate } from '../../router'
import { Tabs } from '../../ui'

type Tab = 'board' | 'games' | 'patterns'
const PAGES: Record<Tab, string> = { board: '/analyse', games: '/analyse/games', patterns: '/analyse/patterns' }

/** Between the three pages of Analyse. */
export function AnalyseTabs({ at }: { at: Tab }) {
  return (
    <Tabs
      options={[{ id: 'board', label: 'Board' }, { id: 'games', label: 'Games' }, { id: 'patterns', label: 'Patterns' }]}
      value={at} onChange={(tab: Tab) => navigate(PAGES[tab])} label="Analyse"
    />
  )
}
