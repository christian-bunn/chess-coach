import { useEffect, useRef, useState, type ReactNode } from 'react'
import { MOST_INCREMENT, MOST_MINUTES, TIME_CONTROLS, UNTIMED, timeControl } from '../../board/clock'
import { Board } from '../../board/Board'
import { gameFrom, squaresOf, type Side } from '../../board/game'
import { useApp, type PlayFromRequest } from '../../state'
import { Button, Chip, Failed, Icon, Loading, Page, Stat, Tabs, type IconName } from '../../ui'
import { playApi, type Bot, type BotWithRecord, type Opponents, type PracticeOpening } from './api'
import { BotAvatar } from './BotAvatar'
import type { Assistance } from './useCoachGame'
import './play.css'

const MODES: { id: Assistance; label: string; icon: IconName; about: string }[] = [
  { id: 'coached', label: 'Coached', icon: 'bulb', about: 'Comments, hints, and another try when you slip up.' },
  { id: 'graded', label: 'Graded', icon: 'chart', about: 'Every move is graded, but there are no hints or take-backs.' },
  { id: 'unassisted', label: 'Unassisted', icon: 'lock', about: 'A real game: no help at all until the review.' },
]

const COLOURS = { white: 'White', black: 'Black', random: 'Random colour' }

export interface Choices {
  bot: Bot
  color: Side | 'random'
  assistance: Assistance
  timing: string
  practising: PracticeOpening | null
}

interface SetupProps {
  /** The opponent to start with, if one was asked for (an address like /play/new?bot=wren). */
  wanted: string | null
  assistance: Assistance
  timing: string
  /** Playing on from this position, rather than a game from the start. */
  from?: PlayFromRequest
  /** Who's being played now: starting this game ends that one. */
  playing: string | null
  onStart: (choices: Choices) => void
  onCancel?: () => void
}

const KEY = 'chess-coach.new-game'
/** The colour and the opening chosen last time. (The help and the time are remembered with the game.) */
function remembered(): { color: Side | 'random'; practice: string } {
  try {
    return { color: 'white', practice: '', ...(JSON.parse(localStorage.getItem(KEY) ?? '{}') as object) }
  } catch {
    return { color: 'white', practice: '' }
  }
}

/** Choosing who to play and how: a new game, or playing on from a position. */
export function Setup(props: SetupProps) {
  const { connection } = useApp()
  const [found, setFound] = useState<Opponents | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => {
    setError(null)
    playApi.opponents().then(setFound, (e: Error) => setError(e.message))
  }
  useEffect(load, [connection])
  const title = props.from ? 'Play on from here' : 'New game'
  if (error) return <Page title={title}><Failed error={error} onRetry={load} /></Page>
  if (!found) return <Page title={title}><Loading what="Finding your opponents…" /></Page>
  return <Choosing {...props} {...found} title={title} />
}

function Choosing({
  wanted, assistance: lastAssistance, timing: lastTiming, from, playing, onStart, onCancel, bots, rating, suggested,
  openings, title,
}: SetupProps & Opponents & { title: string }) {
  const [last] = useState(remembered)
  const [botId, setBotId] = useState(() => (bots.some((b) => b.id === wanted) ? wanted : suggested.id))
  const [color, setColor] = useState<Side | 'random'>(last.color)
  const [practice, setPractice] = useState(last.practice)
  const [assistance, setAssistance] = useState(lastAssistance)
  const [timing, setTiming] = useState(lastTiming)
  // A time control of their own, as it's typed; null when it's one of the buttons.
  const [custom, setCustom] = useState(() => {
    const tc = timeControl(lastTiming)
    return tc && !TIME_CONTROLS.some((t) => t.id === tc.id) ? { minutes: String(tc.minutes), seconds: String(tc.increment) } : null
  })
  const typeCustom = (typed: { minutes: string; seconds: string }) => {
    setCustom(typed)
    const tc = timeControl(`${typed.minutes}+${typed.seconds || 0}`)
    if (tc) setTiming(tc.id)
  }
  const badClock = custom !== null && !timeControl(`${custom.minutes}+${custom.seconds || 0}`)
  const bot = bots.find((b) => b.id === botId) ?? bots[0]
  const mine = openings.filter((o) => o.side === color)
  const practising = from ? null : (mine.find((o) => o.id === practice) ?? null)

  // Focused, so Enter starts the game straight away.
  const startRow = useRef<HTMLDivElement>(null)
  useEffect(() => startRow.current?.querySelector('button')?.focus({ preventScroll: true }), [])

  const start = () => {
    if (!from) {
      try {
        localStorage.setItem(KEY, JSON.stringify({ color, practice: practising?.id ?? '' }))
      } catch {
        // not remembered; fine
      }
    }
    onStart({ bot, color, assistance, timing, practising })
  }

  return (
    <Page
      title={title}
      intro={
        from
          ? `From the ${from.name}, as ${from.side === 'white' ? 'White' : 'Black'}. Who would you like to play it against?`
          : 'Pick someone to play. Their ratings are approximate.'
      }
      actions={
        rating.games > 0 && (
          <Stat label="Your playing rating" value={rating.rating} note={rating.settled ? undefined : 'still finding your level'} />
        )
      }
    >
      <div className="play-setup">
        <div className="play-bots" role="group" aria-label="Opponent">
          {bots.map((b) => (
            <BotCard key={b.id} bot={b} chosen={b.id === bot.id} suggested={b.id === suggested.id} onChoose={() => setBotId(b.id)} />
          ))}
        </div>

        <section className="play-choices" aria-label="Your game">
          <div className="play-chosen">
            <BotAvatar bot={bot} size={64} />
            <div>
              <h2>{bot.name}</h2>
              <p className="muted">About {bot.rating} · {bot.style}</p>
            </div>
          </div>
          {from && (
            <div className="play-mini">
              <Board
                game={gameFrom(from.moves)} orientation={from.side} interactive={false} userColor="w" badge={null} arrows={[]}
                lastMove={from.moves.length ? squaresOf(from.moves.at(-1)!) : null} onMove={() => {}} animate={false} coordinates={false}
              />
            </div>
          )}
          <p className="play-tip"><Icon name="target" /><span><strong>To beat it:</strong> {bot.tip}</span></p>

          {!from && (
            <Choice label="Your colour">
              <Tabs
                label="Your colour" value={color} onChange={setColor}
                options={[
                  { id: 'white', label: <><i className="play-side white" /> White</> },
                  { id: 'random', label: 'Random' },
                  { id: 'black', label: <><i className="play-side black" /> Black</> },
                ]}
              />
            </Choice>
          )}
          {!from && color !== 'random' && (
            <Choice label="Practise an opening">
              <select value={practising?.id ?? ''} onChange={(e) => setPractice(e.target.value)} aria-label="Practise an opening">
                <option value="">Whatever comes up</option>
                {mine.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            </Choice>
          )}
          <Choice label="Help">
            <div className="play-modes">
              {MODES.map((m) => (
                <button
                  key={m.id} type="button" className={m.id === assistance ? 'active' : ''} aria-pressed={m.id === assistance}
                  onClick={() => setAssistance(m.id)}
                >
                  <Icon name={m.icon} />
                  <span><strong>{m.label}</strong><small>{m.about}</small></span>
                </button>
              ))}
            </div>
            <p className="play-note">
              {assistance === 'coached'
                ? "Coached games don't change your rating."
                : from ? "Games from a set position don't change your rating." : 'This game counts towards your rating.'}
            </p>
          </Choice>
          <Choice label="Clock">
            <div className="play-times">
              {[{ id: UNTIMED, label: 'None' }, ...TIME_CONTROLS].map((t) => (
                <button
                  key={t.id} type="button" className={!custom && timing === t.id ? 'active' : ''} aria-pressed={!custom && timing === t.id}
                  onClick={() => {
                    setCustom(null)
                    setTiming(t.id)
                  }}
                >
                  {t.label}
                </button>
              ))}
              <button
                type="button" className={custom ? 'active' : ''} aria-pressed={!!custom}
                onClick={() => {
                  const tc = timeControl(timing)
                  if (!custom) typeCustom({ minutes: String(tc?.minutes ?? 20), seconds: String(tc?.increment ?? 0) })
                }}
              >
                Custom
              </button>
            </div>
            {custom && (
              <div className="play-custom">
                <label>
                  <input
                    type="number" min={1} max={MOST_MINUTES} inputMode="numeric" value={custom.minutes}
                    onChange={(e) => typeCustom({ ...custom, minutes: e.target.value })}
                  />
                  minutes each
                </label>
                <label>
                  <input
                    type="number" min={0} max={MOST_INCREMENT} inputMode="numeric" value={custom.seconds}
                    onChange={(e) => typeCustom({ ...custom, seconds: e.target.value })}
                  />
                  seconds a move
                </label>
              </div>
            )}
            {badClock && <p className="play-note" role="status">Between 1 and {MOST_MINUTES} whole minutes, and up to {MOST_INCREMENT} seconds a move.</p>}
            {!custom && timing.includes('+') && <p className="play-note">Minutes each, then the seconds you get back after every move.</p>}
          </Choice>

          <div className="play-start">
            <p className="play-note">
              {[
                from ? COLOURS[from.side] : COLOURS[color], MODES.find((m) => m.id === assistance)?.label,
                badClock ? null : (timeControl(timing)?.label ?? 'No clock'), practising?.name,
              ].filter(Boolean).join(' · ')}
            </p>
            {playing && <p className="play-note">This ends your game against {playing}, with no result.</p>}
            <div ref={startRow}>
              <Button variant="primary" size="large" icon="start" onClick={start} disabled={badClock}>Play {bot.name}</Button>
              {onCancel && <Button size="large" onClick={onCancel}>{playing && !from ? 'Back to my game' : 'Cancel'}</Button>}
            </div>
          </div>
        </section>
      </div>
    </Page>
  )
}

function Choice({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="play-choice">
      <h3>{label}</h3>
      {children}
    </div>
  )
}

function BotCard({ bot, chosen, suggested, onChoose }: { bot: BotWithRecord; chosen: boolean; suggested: boolean; onChoose: () => void }) {
  const { wins, losses, draws } = bot.record
  const played = wins + losses + draws > 0
  return (
    <button type="button" className={`play-bot ${chosen ? 'chosen' : ''}`} aria-pressed={chosen} onClick={onChoose}>
      <span className="play-bot-head">
        <BotAvatar bot={bot} size={46} />
        <span>
          <strong>{bot.name}</strong>
          <span className="play-bot-rating">{bot.rating}</span>
        </span>
        {suggested && <Chip tone="accent">Good match</Chip>}
      </span>
      <span className="play-bot-about">{bot.about}</span>
      {played && (
        <span className="play-bot-record">
          You: {[wins && `${wins} won`, draws && `${draws} drawn`, losses && `${losses} lost`].filter(Boolean).join(', ')}
        </span>
      )}
    </button>
  )
}
