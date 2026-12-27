import { useRoute } from '../../router'
import '../endgames/endgames.css'
import '../games/games.css'
import { Choose } from './Choose'
import { GuessGame } from './GuessGame'
import './guess.css'

/** /analyse/guess: which game, and which side. /analyse/guess/<game id>?side=white|black: going through it. */
export default function GuessPage() {
  const { parts, query } = useRoute()
  if (!parts[2]) return <Choose />
  const side = query.get('side')
  return <GuessGame key={parts[2]} id={parts[2]} side={side === 'white' || side === 'black' ? side : null} />
}
