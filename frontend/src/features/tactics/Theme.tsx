import { useEffect, useMemo, useState } from 'react'
import type { BoardProps } from '../../board/Board'
import { MOVE_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf } from '../../board/game'
import { navigate, useRoute } from '../../router'
import { Button, Chip, Empty, Failed, Icon, Loading, Page } from '../../ui'
import { tactics, type ThemePage } from './api'
import { Strength } from './Strength'
import { Trainer, type Source } from './Trainer'
import { useKeys } from './useKeys'

const BACK = { to: '/tactics', label: 'Tactics' }
const MIX = 'mix'

/** What a theme is and how to spot it, with one on the board; then puzzles of it. "mix" is a warm-up with a bit of
 * everything, or of the themes in `?tags=`, and goes straight to the puzzles. */
export function Theme({ tag, playing }: { tag: string; playing: boolean }) {
  const { query } = useRoute()
  const count = Math.max(0, Math.min(50, Math.round(Number(query.get('count')) || 0))) || undefined
  const tags = (query.get('tags') ?? '').split(',').filter(Boolean)
  if (tag === MIX) {
    return <Practice title={tags.length ? 'Mixed practice' : 'Warm-up'} tags={tags.length ? tags : [MIX]} count={count} />
  }
  return playing ? <ThemePractice key={tag} tag={tag} count={count} /> : <Intro key={tag} tag={tag} count={count} />
}

const intro = (tag: string, count?: number) => `/tactics/theme/${tag}${count ? `?count=${count}` : ''}`

function ThemePractice({ tag, count }: { tag: string; count?: number }) {
  const [name, setName] = useState('')
  useEffect(() => {
    // Only for the title. Whether there is such a theme is the puzzles' business.
    tactics.theme(tag).then((t) => setName(t.name), () => {})
  }, [tag])
  return <Practice title={name || 'Practice'} tags={[tag]} count={count} back={{ to: intro(tag, count), label: name || 'About it' }} />
}

function Practice({ title, tags, count, back = BACK }: { title: string; tags: string[]; count?: number; back?: typeof BACK }) {
  const key = tags.join('+')
  const source = useMemo<Source>(() => ({
    first: () => tactics.next(key.split('+')),
    answer: (puzzle, answer) => tactics.result(puzzle.id, 'theme', answer, { tags: key.split('+'), more: true }),
  }), [key])
  const today = new Date().toDateString()
  return (
    <Trainer
      key={`${key}${count}`} title={title} back={back} source={source} known={tags} count={count} more
      keep={count ? `${key}-${count}-${today}` : undefined}
      empty={
        <Empty icon="target" title="No puzzles for this one" action={<Button variant="primary" to="/tactics">Back to Tactics</Button>}>
          Try another theme.
        </Empty>
      }
    />
  )
}

function Intro({ tag, count }: { tag: string; count?: number }) {
  const [theme, setTheme] = useState<ThemePage | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => {
    setError(null)
    tactics.theme(tag).then(setTheme, (e: Error) => setError(e.message))
  }
  useEffect(load, [tag])
  const start = () => navigate(`/tactics/theme/${tag}/play${count ? `?count=${count}` : ''}`)
  useKeys(theme !== null, start)

  const example = theme?.example
  const board = useMemo((): BoardProps | null => {
    if (!example) return null
    const { from, to } = squaresOf(example.move)
    return {
      game: gameFrom([], example.fen), orientation: example.side, interactive: false, userColor: 'w', lastMove: example.played ? { from, to } : null, badge: null,
      arrows: [{ startSquare: from, endSquare: to, color: MOVE_ARROW }], onMove: () => {}, animate: false,
      marks: Object.fromEntries(example.squares.map((s) => [s, 'info' as const])),
    }
  }, [example])

  if (error || !theme) {
    return <Page title="Tactics" back={BACK}>{error ? <Failed error={error} onRetry={load} /> : <Loading />}</Page>
  }
  const panel = (
    <div className="tactics-panel">
      <p className="tactics-what">{theme.what}</p>
      <div>
        <h3>How to spot one</h3>
        <ul className="tactics-spot">
          {theme.spot.map((line) => <li key={line}>{line}</li>)}
        </ul>
      </div>
      {example && <p className="tactics-caption"><Icon name="eye" /> <span>On the board: {example.caption}</span></p>}
      <Strength theme={theme} own={theme.own_rating} />
      <div className="tactics-buttons">
        <Button variant="primary" size="large" icon="start" onClick={start}>{count ? `Start: ${count} puzzles` : 'Start'}</Button>
        {!count && <Button size="large" to={`/tactics/theme/${tag}/play?count=10`}>Just 10</Button>}
      </div>
      {theme.learn && (
        <p className="muted">
          New to this? Start with <a className="tactics-link" href={`#${theme.learn.to}`}>{theme.learn.title}</a>.
        </p>
      )}
    </div>
  )
  if (!board) return <Page title={theme.name} back={BACK}>{panel}</Page>
  return (
    <BoardStage title={theme.name} back={BACK} board={board} taken={false} meta={theme.weak && <Chip tone="accent">Worth practising</Chip>}>
      {panel}
    </BoardStage>
  )
}
