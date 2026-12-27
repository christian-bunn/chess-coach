import { navigate } from '../../router'
import { Tabs } from '../../ui'

type Tab = 'board' | 'games' | 'patterns' | 'guess'
const PAGES: Record<Tab, string> = { board: '/analyse', games: '/analyse/games', patterns: '/analyse/patterns', guess: '/analyse/guess' }

/** Between the four pages of Analyse. */
export function AnalyseTabs({ at }: { at: Tab }) {
  return (
    <Tabs
      options={[{ id: 'board', label: 'Board' }, { id: 'games', label: 'Games' }, { id: 'patterns', label: 'Patterns' }, { id: 'guess', label: 'Guess the move' }]}
      value={at} onChange={(tab: Tab) => navigate(PAGES[tab])} label="Analyse"
    />
  )
}
