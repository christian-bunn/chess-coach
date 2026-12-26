import { useState } from 'react'
import type { Level } from '../../api'
import type { Assistance } from './useCoachGame'
import { MODES } from './NewGame'

interface PlayFromProps {
  /** Where the game starts: "Italian Game", "3...d5 4.Qa4", ... */
  name: string
  side: 'white' | 'black'
  levels: Level[]
  /** The last game's opponent and mode, so the choices carry over. */
  initialLevel: string
  initialAssistance: Assistance
  /** A game is in progress, and starting this one replaces it. */
  replacing: boolean
  onPlay: (level: Level, assistance: Assistance) => void
  onCancel: () => void
}

/** Choosing the opponent (and the coach's mode) for a game played on from an opening position. */
export function PlayFrom({ name, side, levels, initialLevel, initialAssistance, replacing, onPlay, onCancel }: PlayFromProps) {
  const [levelId, setLevelId] = useState(initialLevel)
  const [assistance, setAssistance] = useState(initialAssistance)
  const level = levels.find((l) => l.id === levelId) ?? levels[0]
  return (
    <section className="new-game" aria-label="Play on from here">
      <h2>Play on from here</h2>
      <p className="muted">
        From the {name}, as {side === 'white' ? 'White' : 'Black'}.
      </p>
      <fieldset>
        <legend>Opponent</legend>
        <div className="levels">
          {levels.map((l) => (
            <button key={l.id} className={l.id === levelId ? 'active' : ''} onClick={() => setLevelId(l.id)}>
              <strong>{l.name}</strong>
              <span>~{l.elo}</span>
            </button>
          ))}
        </div>
        {level && <p className="muted">{level.description}</p>}
      </fieldset>
      <fieldset>
        <legend>Coach</legend>
        <div className="segmented">
          {MODES.map((m) => (
            <button key={m.id} className={assistance === m.id ? 'active' : ''} onClick={() => setAssistance(m.id)}>
              {m.label}
            </button>
          ))}
        </div>
        <p className="muted">{MODES.find((m) => m.id === assistance)?.about}</p>
      </fieldset>
      {replacing && <p className="practice wrong">Your game in progress will be replaced.</p>}
      <div className="row">
        <button className="primary" disabled={!level} onClick={() => level && onPlay(level, assistance)}>
          ♟ Play
        </button>
        <button onClick={onCancel}>Cancel</button>
      </div>
    </section>
  )
}
