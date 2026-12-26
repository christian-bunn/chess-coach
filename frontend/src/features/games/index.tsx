import { useEffect, useState } from 'react'
import { ReviewStage } from '../../review/ReviewStage'
import { navigate, useRoute } from '../../router'
import { Button, Page } from '../../ui'
import { SavedGames, matchup, savedOn } from './SavedGames'
import { useSavedGames } from './useSavedGames'

/** The student's games, each opening into its review. */
export default function GamesPage() {
  const { parts } = useRoute()
  const id = parts[2]
  const saved = useSavedGames()
  const [confirming, setConfirming] = useState(false)
  useEffect(() => {
    setConfirming(false)
    if (id) saved.show(id).catch(() => navigate('/analyse/games', { replace: true }))
    else saved.close()
  }, [id])

  if (id && saved.open) {
    const { summary, review } = saved.open
    const back = () => navigate('/analyse/games')
    return (
      <ReviewStage
        key={summary.id}
        review={review}
        subtitle={`${matchup(summary)} · ${savedOn(summary.saved)}`}
        onClose={back}
        closeLabel="All games"
        actions={
          confirming ? (
            <>
              <Button size="small" variant="danger" onClick={() => void saved.remove(summary.id).then(back)}>Delete for good</Button>
              <Button size="small" onClick={() => setConfirming(false)}>Keep it</Button>
            </>
          ) : (
            <Button size="small" icon="trash" onClick={() => setConfirming(true)}>Delete</Button>
          )
        }
      />
    )
  }
  return (
    <Page title="Your games" intro="Games you've saved, with their grades and the moments that mattered.">
      <SavedGames games={saved.games} onOpen={(g) => navigate(`/analyse/games/${g}`)} onDelete={(g) => void saved.remove(g)} />
    </Page>
  )
}
