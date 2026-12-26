import { Button, Card, Failed, ProgressBar } from '../../ui'
import type { QueueState } from './useQueue'

/** "about 4 minutes", from a rough guess in seconds. */
function about(seconds: number): string {
  if (seconds < 90) return 'about a minute'
  const minutes = Math.round(seconds / 60)
  if (minutes < 90) return `about ${minutes} minutes`
  return `about ${Math.round(minutes / 60)} hours`
}

/** Something asked of it that didn't get through. */
export function QueueFailed({ failed }: { failed: NonNullable<QueueState['failed']> }) {
  return <Failed error={failed.error} onRetry={failed.retry} />
}

/** How going over the games is coming along, while there's something to say about it. */
export function QueueCard({ queue, change, failed }: QueueState) {
  if (failed) return <QueueFailed failed={failed} />
  if (!queue || (queue.waiting === 0 && queue.stopped === 0)) return null
  const { state, waiting, finished, stopped, current, seconds_left, problem } = queue
  if (waiting === 0) {
    return (
      <Card className="games-queue">
        <p>{stopped === 1 ? "One game hasn't been gone over." : `${stopped} games haven't been gone over.`} {problem}</p>
        <Button size="small" icon="refresh" onClick={() => void change({ again: true })}>Go over {stopped === 1 ? 'it' : 'them'}</Button>
      </Card>
    )
  }
  const left = `${waiting} ${waiting === 1 ? 'game' : 'games'} to go`
  const text = {
    idle: left,
    working: `${left}${seconds_left === null ? '' : `, ${about(seconds_left)}`}.${current ? ` Now: ${current.opponent}, move ${current.move} of ${current.of}.` : ''}`,
    aside: `${left}. Waiting until the engine is free, so it doesn't slow down what you're doing.`,
    paused: `${left}. Paused.`,
  }[state]
  return (
    <Card className="games-queue">
      <div>
        <strong>Going over your games</strong>
        <p className="muted" role="status">{text} {problem}</p>
        <ProgressBar value={finished / Math.max(1, finished + waiting)} label="Games gone over" />
      </div>
      <div className="games-queue-buttons">
        <Button size="small" icon={queue.paused ? 'start' : 'pause'} onClick={() => void change({ paused: !queue.paused })}>
          {queue.paused ? 'Carry on' : 'Pause'}
        </Button>
        <Button size="small" variant="quiet" onClick={() => void change({ stop: true })} title="Leave the rest as they are. You can start them again.">
          Stop
        </Button>
      </div>
    </Card>
  )
}
