import { useEffect, useRef, useState, type ReactNode } from 'react'
import { MOST_INCREMENT, MOST_MINUTES, TIME_CONTROLS, UNTIMED, timeControl } from '../../board/clock'
import { Board } from '../../board/Board'
import { squaresOf, type Side } from '../../board/game'
import { Link } from '../../router'
import { useApp, type PlayFromRequest } from '../../state'
import { Button, Chip, Failed, Icon, Loading, Page, Stat, Tabs, type IconName } from '../../ui'
import { playApi, type Bot, type BotWithRecord, type Opponents, type PracticeOpening } from './api'
import { BotAvatar } from './BotAvatar'
import { FEWEST_GAMES } from './faced'
import { isNormalStart, readPosition, useStartingPoint } from './position'
import type { Assistance } from './useCoachGame'
import './play.css'

const MODES: { id: Assistance; label: string; icon: IconName; about: string }[] = [
  { id: 'coached', label: 'Coached', icon: 'bulb', about: 'Comments, hints, and another try when you slip up.' },
  { id: 'graded', label: 'Graded', icon: 'chart', about: 'Every move is graded, but there are no hints or take-backs.' },
  { id: 'unassisted', label: 'Unassisted', icon: 'lock', about: 'A real game: no help at all until the review.' },
]

const CLOCKS = [{ id: UNTIMED, label: 'None' }, ...TIME_CONTROLS]

const COLOURS = { white: 'White', black: 'Black', random: 'Random colour' }

export interface Choices {
  bot: Bot
  color: Side | 'random'
  assistance: Assistance
  timing: string
  practising: PracticeOpening | null
  /** The position to start from, if one was set up. */
  fen: string | null
  /** The bot answers as the student's own opponents did, for as long as their games go. */
  faced: boolean
}

interface SetupProps {
  /** The opponent to start with, if one was asked for (an address like /play/new?bot=wren). */
  wanted: string | null
  assistance: Assistance
  timing: string
  /** Playing on from this position, rather than a game from the start. */
  from?: PlayFromRequest
  /** A position to begin with in the box for one (an address like /play/new?fen=...). */
  position?: string | null
  /** Whether the bot is to open as the student's own opponents did, if the address says (/play/new?faced=1). */
  faced?: boolean
  /** Who's being played now: starting this game ends that one. */
  playing: string | null
  onStart: (choices: Choices) => void
  onCancel?: () => void
}

const KEY = 'chess-coach.new-game'
interface Remembered { color: Side | 'random'; practice: string; faced: boolean }
/** The colour and the openings chosen last time. (The help and the time are remembered with the game.) */
function remembered(): Remembered {
  const usual: Remembered = { color: 'white', practice: '', faced: false }
  try {
    return { ...usual, ...(JSON.parse(localStorage.getItem(KEY) ?? '{}') as object) }
  } catch {
    return usual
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
  const { faced: games, ...rest } = found
  return <Choosing {...props} {...rest} games={games} title={title} />
}

function Choosing({
  wanted, assistance: lastAssistance, timing: lastTiming, from, position, faced: asked, games, playing, onStart, onCancel, bots, rating,
  suggested, openings, title,
}: SetupProps & Omit<Opponents, 'faced'> & { games: Opponents['faced']; title: string }) {
  const { connection } = useApp()
  const [last] = useState(remembered)
  const [botId, setBotId] = useState(() => (bots.some((b) => b.id === wanted) ? wanted : suggested.id))
  const [color, setColor] = useState<Side | 'random'>(last.color)
  const [practice, setPractice] = useState(last.practice)
  const [wantsFaced, setWantsFaced] = useState(asked ?? last.faced)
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
  const pickClock = (id: string) => {
    setCustom(null)
    setTiming(id)
  }
  const ownClock = () => {
    const tc = timeControl(timing)
    if (!custom) typeCustom({ minutes: String(tc?.minutes ?? 20), seconds: String(tc?.increment ?? 0) })
  }
  const badClock = custom !== null && !timeControl(`${custom.minutes}+${custom.seconds || 0}`)
  const bot = bots.find((b) => b.id === botId) ?? bots[0]
  const said = record(bot)
  const mine = openings.filter((o) => o.side === color)
  // A position to start from, as it's typed; null while that's put away.
  const [typed, setTyped] = useState<string | null>(position || null)
  const read = !from && typed?.trim() ? readPosition(typed) : null
  const pasted = read && 'fen' in read ? read.fen : null
  const fen = pasted && !isNormalStart(pasted) ? pasted : null
  const point = useStartingPoint(from?.fen ?? fen, from?.moves ?? [], connection)
  const problem = read && 'problem' in read ? read.problem : point.problem
  const cantStart = badClock || problem !== null || point.checking || (typed !== null && !pasted && !from)
  // Not one reached by moves: how such a game goes says nothing about either player.
  const setUp = from ? !!from.fen : fen !== null
  const practising = from || typed !== null ? null : (mine.find((o) => o.id === practice) ?? null)
  const toMove: Side = point.game?.turn() === 'b' ? 'black' : 'white'

  // The games there are to open from, on the side they'll have. The choice is kept while there are too few.
  const side = from ? from.side : color
  const toFollow = side === 'random' ? Math.max(games.white, games.black) : games[side]
  const canFollow = toFollow >= FEWEST_GAMES
  const faced = wantsFaced && canFollow

  // Focused, so Enter starts the game straight away: once, as soon as it can be pressed.
  const startRow = useRef<HTMLDivElement>(null)
  const focused = useRef(false)
  useEffect(() => {
    if (focused.current || point.checking) return
    focused.current = true
    if (!(document.activeElement instanceof HTMLInputElement)) startRow.current?.querySelector('button')?.focus({ preventScroll: true })
  }, [point.checking])

  const start = () => {
    try {
      const chosen = !from && typed === null ? { color, practice: practising?.id ?? '' } : { color: last.color, practice: last.practice }
      localStorage.setItem(KEY, JSON.stringify({ ...chosen, faced: wantsFaced }))
    } catch {
      // not remembered; fine
    }
    onStart({ bot, color, assistance, timing, practising, fen, faced })
  }

  return (
    <Page
      title={title}
      intro={
        from
          ? `From the ${from.name}, as ${from.side === 'white' ? 'White' : 'Black'}. Who would you like to play it against?`
          : 'Pick someone to play. Ratings are approximate.'
      }
      actions={
        rating.games > 0 && (
          <div className="play-rating">
            <Stat label="Your playing rating" value={rating.rating} note={rating.settled ? undefined : 'still finding your level'} />
          </div>
        )
      }
    >
      {/* The Play tab opens this page whether or not a game is going, so a game that is comes first. */}
      {playing && !from && onCancel && (
        <div className="play-waiting" role="status">
          <p><i aria-hidden />Your game against {playing} is waiting.</p>
          <Button icon="pawn" onClick={onCancel}>Back to my game</Button>
        </div>
      )}
      <div className="play-setup">
        <div className="play-bots" role="group" aria-label="Opponent">
          {bots.map((b) => (
            <BotCard key={b.id} bot={b} chosen={b.id === bot.id} suggested={b.id === suggested.id} onChoose={() => setBotId(b.id)} />
          ))}
        </div>

        <section className="play-choices" aria-label="Your game">
          <div className="play-who">
            <div className="play-chosen">
              <BotAvatar bot={bot} size={64} />
              <div>
                <h2>{bot.name}</h2>
                <p className="muted">About {bot.rating} · {bot.style}</p>
              </div>
            </div>
            {/* On a phone the cards to choose from are only a name and a rating: the rest is said here. */}
            <p className="play-who-about">{bot.about}{said && <span className="muted"> {said}.</span>}</p>
            <p className="play-tip"><Icon name="target" /><span><strong>To beat it:</strong> {bot.tip}</span></p>
          </div>
          {from && point.game && (
            <div className="play-mini">
              <Board
                game={point.game} orientation={from.side} interactive={false} userColor="w" badge={null} arrows={[]}
                lastMove={from.moves.length ? squaresOf(from.moves.at(-1)!) : null} onMove={() => {}} animate={false} coordinates={false}
              />
            </div>
          )}
          {from && problem && <p className="play-note" role="alert">{problem}</p>}

          <div className="play-options">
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
            {!from && typed === null && color !== 'random' && (
              <Choice label="Practise an opening">
                <select value={practising?.id ?? ''} onChange={(e) => setPractice(e.target.value)} aria-label="Practise an opening">
                  <option value="">Whatever comes up</option>
                  {mine.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </Choice>
            )}
            <div className="play-choice">
              <div className="play-faced">
                <h3 id="play-faced">Openings your opponents play</h3>
                <button
                  type="button" role="switch" className="switch" aria-checked={faced} aria-labelledby="play-faced" aria-describedby="play-faced-says"
                  disabled={!canFollow} onClick={() => setWantsFaced(!wantsFaced)}
                >
                  <span />
                </button>
              </div>
              <p className="play-note" id="play-faced-says">
                {canFollow
                  ? `${bot.name} answers with what your real opponents played, as often as they played it, then goes its own way. ${drawsOn(side, games)}`
                  : <>
                      {toFollow === 0 ? 'There are no games to go by yet' : 'One game isn’t enough to go by'}
                      {side === 'random' ? '' : ` with you as ${COLOURS[side]}`}. <Link to="/analyse/games/import">Bring in your games</Link> from
                      Chess.com or Lichess first.
                    </>}
              </p>
            </div>
            {!from && (typed === null ? (
              <Button className="play-place" size="small" variant="quiet" icon="pawn" onClick={() => setTyped('')}>Start from a position</Button>
            ) : (
              <Choice label="Start from a position">
                <input
                  type="text" className="play-fen" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus={!position}
                  placeholder="Paste a position (FEN)" aria-label="The position, as FEN" aria-describedby="play-fen-says"
                  spellCheck={false} autoComplete="off" autoCapitalize="off"
                />
                {pasted && point.game && (
                  <div className="play-mini">
                    <Board
                      game={point.game} orientation={color === 'black' ? 'black' : 'white'} interactive={false} userColor="w" badge={null}
                      arrows={[]} lastMove={null} onMove={() => {}} animate={false} coordinates={false}
                    />
                  </div>
                )}
                <p className="play-note" id="play-fen-says" role="status">
                  {problem
                    ?? (!pasted ? 'Copy position, on the puzzles and in a review, gives you one to paste here.'
                      : !fen ? 'That’s the normal starting position, so this is an ordinary game.'
                        : point.checking ? 'Checking the position…'
                          : `${toMove === 'white' ? 'White' : 'Black'} to move${color === 'random' ? '' : color === toMove ? ', so you begin' : `, so ${bot.name} begins`}.`)}
                </p>
                <Button className="play-place" size="small" variant="quiet" onClick={() => setTyped(null)}>Use the normal start</Button>
              </Choice>
            ))}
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
              <p className="play-note play-mode-about">{MODES.find((m) => m.id === assistance)?.about}</p>
              <p className="play-note">
                {setUp
                  ? "From a set position, so it doesn't count towards your rating or your record against anyone."
                  : assistance === 'coached'
                    ? "Coached games don't change your rating."
                    : from ? "Games from a set position don't change your rating." : 'This game counts towards your rating.'}
              </p>
            </Choice>
            <Choice label="Clock">
              {/* The same choice as the buttons under it: a phone shows this one, a wider screen those. */}
              <select
                className="play-times-list" aria-label="Clock" value={custom ? 'custom' : timing}
                onChange={(e) => (e.target.value === 'custom' ? ownClock() : pickClock(e.target.value))}
              >
                {CLOCKS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                <option value="custom">Custom</option>
              </select>
              <div className="play-times">
                {CLOCKS.map((t) => (
                  <button
                    key={t.id} type="button" className={!custom && timing === t.id ? 'active' : ''} aria-pressed={!custom && timing === t.id}
                    onClick={() => pickClock(t.id)}
                  >
                    {t.label}
                  </button>
                ))}
                <button type="button" className={custom ? 'active' : ''} aria-pressed={!!custom} onClick={ownClock}>Custom</button>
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
          </div>

          <div className="play-start">
            <p className="play-note">
              {[
                from ? COLOURS[from.side] : COLOURS[color], MODES.find((m) => m.id === assistance)?.label,
                badClock ? null : (timeControl(timing)?.label ?? 'No clock'), practising?.name,
                faced && 'Openings your opponents play',
                fen && 'From a position',
              ].filter(Boolean).join(' · ')}
            </p>
            {playing && <p className="play-note">This ends your game against {playing}, with no result.</p>}
            <div ref={startRow}>
              <Button variant="primary" size="large" icon="start" onClick={start} disabled={cantStart}>Play {bot.name}</Button>
              {/* A game that's going has its button at the top of the page. One that's over is still there to go
                  back to. */}
              {onCancel && (from || !playing) && <Button size="large" onClick={onCancel}>{from ? 'Cancel' : 'Last game'}</Button>}
            </div>
          </div>
        </section>
      </div>
    </Page>
  )
}

/** How many games a bot that follows the student's opponents has to go by. */
function drawsOn(side: Side | 'random', games: Opponents['faced']): string {
  const count = (n: number) => `${n} ${n === 1 ? 'game' : 'games'}`
  return side === 'random'
    ? `It draws on the ${count(games.white + games.black)} you’ve brought in: ${games.white} as White, ${games.black} as Black.`
    : `It draws on the ${count(games[side])} you’ve brought in as ${COLOURS[side]}.`
}

function Choice({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="play-choice">
      <h3>{label}</h3>
      {children}
    </div>
  )
}

/** "You: 2 won, 1 lost", or nothing before the first game against it. */
function record(bot: BotWithRecord): string {
  const { wins, losses, draws } = bot.record
  const counts = [wins && `${wins} won`, draws && `${draws} drawn`, losses && `${losses} lost`].filter(Boolean)
  return counts.length > 0 ? `You: ${counts.join(', ')}` : ''
}

function BotCard({ bot, chosen, suggested, onChoose }: { bot: BotWithRecord; chosen: boolean; suggested: boolean; onChoose: () => void }) {
  const said = record(bot)
  return (
    <button type="button" className={`play-bot ${chosen ? 'chosen' : ''}`} aria-pressed={chosen} onClick={onChoose}>
      <span className="play-bot-head">
        <BotAvatar bot={bot} size={46} />
        <span>
          <strong>{bot.name}</strong>
          <span className="play-bot-rating">{bot.rating}<span className="play-bot-style"> · {bot.style}</span></span>
        </span>
        {suggested && <Chip tone="accent">Good match</Chip>}
      </span>
      <span className="play-bot-about">{bot.about}</span>
      {said && <span className="play-bot-record">{said}</span>}
    </button>
  )
}
