import { useState } from 'react'
import type { ReviewSnapshot } from '../../board/game'
import { Button } from '../../ui'
import type { Assistance } from '../play/useCoachGame'
import { saveGame } from './useSavedGames'

/** Keeps a reviewed game, to go over again later. */
export function SaveGame({ review, opponent, assistance }: { review: ReviewSnapshot; opponent: string | null; assistance: Assistance }) {
  const [saved, setSaved] = useState<ReviewSnapshot | null>(null)
  const [state, setState] = useState<'idle' | 'saving' | 'failed'>('idle')
  const done = saved === review
  const save = async () => {
    setState('saving')
    try {
      await saveGame(review, opponent, assistance)
      setSaved(review)
      setState('idle')
    } catch {
      setState('failed')
    }
  }
  return (
    <Button size="small" icon={done ? 'check' : 'save'} onClick={() => void save()} disabled={done || state === 'saving'} title="Keep this game with your others">
      {done ? 'Saved' : state === 'saving' ? 'Saving…' : state === 'failed' ? "Couldn't save: try again" : 'Save game'}
    </Button>
  )
}
