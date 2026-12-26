import { useRoute } from '../../router'
import { AnalysisBoard } from './AnalysisBoard'
import '../games/games.css'
import './analyse.css'
import { Patterns } from './Patterns'

/** Analyse: the board for trying things, and what the student's games say. (The games themselves: features/games.) */
export default function AnalysePage() {
  const { parts } = useRoute()
  return parts[1] === 'patterns' ? <Patterns /> : <AnalysisBoard />
}
