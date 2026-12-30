import { useEffect, useState, type ReactNode } from 'react'
import { request } from '../../api'
import { PIECE_SETS, piecesOf } from '../../board/pieces'
import { setSoundsOn, setVolume, soundsOn, volume } from '../../board/sounds'
import { BOARD_THEMES, boardColours, setPrefs, usePrefs, type Speed } from '../../prefs'
import { useApp } from '../../state'
import { Button, Page, Section, Tabs } from '../../ui'
import { askAccess, type Access } from '../../ui/Gate'
import { showShortcuts } from '../../ui/Shortcuts'
import { ProfileSettings } from '../home/ProfileSettings'
import type { CoachMode, RetryMode } from '../play/useCoachGame'

function Row({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  return (
    <div className="setting-row">
      <div>
        <strong>{title}</strong>
        {about && <p className="muted">{about}</p>}
      </div>
      {children}
    </div>
  )
}

function Switch({ on, onChange, label }: { on: boolean; onChange: (on: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className="switch" onClick={() => onChange(!on)}><span /></button>
}

export default function SettingsPage() {
  const prefs = usePrefs()
  const { coach, voiceAvailable } = useApp()
  const [sounds, setSounds] = useState(soundsOn)
  const colours = boardColours(prefs.board)
  const [loud, setLoud] = useState(volume)
  return (
    <Page title="Settings">
      <ProfileSettings />
      <Section title="Look">
        <Row title="Theme">
          <Tabs
            label="Theme" value={prefs.theme} onChange={(theme) => setPrefs({ theme })}
            options={[{ id: 'dark', label: 'Dark' }, { id: 'light', label: 'Light' }, { id: 'system', label: 'Same as Mac' }]}
          />
        </Row>
        <Row title="Board">
          <div className="board-swatches">
            {BOARD_THEMES.map((t) => (
              <button
                key={t.id} type="button" className={prefs.board === t.id ? 'active' : ''} aria-pressed={prefs.board === t.id}
                onClick={() => setPrefs({ board: t.id })}
              >
                <span style={{ background: `conic-gradient(${t.dark} 25%, ${t.light} 0 50%, ${t.dark} 0 75%, ${t.light} 0)` }} />
                {t.name}
              </button>
            ))}
          </div>
        </Row>
        <Row title="Pieces">
          <div className="board-swatches piece-swatches">
            {PIECE_SETS.map((set) => (
              <button
                key={set.id} type="button" className={prefs.pieces === set.id ? 'active' : ''} aria-pressed={prefs.pieces === set.id}
                onClick={() => setPrefs({ pieces: set.id })}
              >
                <span aria-hidden style={{ background: `linear-gradient(90deg, ${colours.light} 50%, ${colours.dark} 50%)` }}>
                  {piecesOf(set.id).bN()}{piecesOf(set.id).wQ()}
                </span>
                {set.name}
              </button>
            ))}
          </div>
        </Row>
        <Row title="Coordinates" about="Letters and numbers along the edge of the board."><Switch label="Coordinates" on={prefs.coordinates} onChange={(coordinates) => setPrefs({ coordinates })} /></Row>
        <Row title="Show where a piece can go" about="Dots on the squares when you pick a piece up."><Switch label="Show where a piece can go" on={prefs.legalMoves} onChange={(legalMoves) => setPrefs({ legalMoves })} /></Row>
        <Row title="Piece movement" about="How fast a piece glides to its square.">
          <Tabs<Speed>
            label="Piece movement" value={prefs.speed} onChange={(speed) => setPrefs({ speed })}
            options={[{ id: 'off', label: 'Instant' }, { id: 'fast', label: 'Fast' }, { id: 'normal', label: 'Normal' }, { id: 'slow', label: 'Slow' }]}
          />
        </Row>
        <Row title="Always promote to a queen" about="A pawn reaching the last rank becomes a queen without asking. Turn it off for the rare time a knight is better.">
          <Switch label="Always promote to a queen" on={prefs.autoQueen} onChange={(autoQueen) => setPrefs({ autoQueen })} />
        </Row>
      </Section>
      <Section title="Puzzles and games">
        <Row title="Straight on to the next puzzle" about="After a puzzle you solve cleanly, the next one comes up by itself. After a miss it always waits, so you can see why.">
          <Switch label="Straight on to the next puzzle" on={prefs.autoNext} onChange={(autoNext) => setPrefs({ autoNext })} />
        </Row>
        <Row title="Moves ahead of time" about="In a game, a move you make while your opponent is thinking is played the moment it's your turn, if it's still possible. Click anywhere else to call it off.">
          <Switch label="Moves ahead of time" on={prefs.premoves} onChange={(premoves) => setPrefs({ premoves })} />
        </Row>
        <Row title="Evaluation bar in games" about="The bar beside the board that shows who's ahead, in coached and graded games.">
          <Switch label="Evaluation bar in games" on={prefs.evalBar} onChange={(evalBar) => setPrefs({ evalBar })} />
        </Row>
      </Section>
      <Section title="Sound">
        <Row title="Board sounds"><Switch label="Board sounds" on={sounds} onChange={(on) => { setSoundsOn(on); setSounds(on) }} /></Row>
        {sounds && (
          <Row title="How loud">
            <input
              type="range" className="volume" min={0} max={1} step={0.05} value={loud} aria-label="How loud the board sounds are"
              onChange={(e) => { setLoud(Number(e.target.value)); setVolume(Number(e.target.value), { sample: false }) }}
              // Heard once when the slider is let go, not at every step along the way.
              onPointerUp={() => setVolume(loud)} onKeyUp={() => setVolume(loud)}
            />
          </Row>
        )}
        {voiceAvailable && (
          <Row title="Coach's voice" about="Read the important comments aloud."><Switch label="Coach's voice" on={coach.voice} onChange={coach.actions.setVoice} /></Row>
        )}
      </Section>
      <Section title="Coached games">
        <Row title="Offer another try" about="When a move goes wrong, the coach can stop and let you take it back.">
          <select value={coach.retryMode} onChange={(e) => coach.actions.setRetryMode(e.target.value as RetryMode)} aria-label="Offer another try">
            <option value="mistakes">After mistakes, missed wins and blunders</option>
            <option value="blunders">After missed wins and blunders</option>
            <option value="off">Never</option>
          </select>
        </Row>
        <Row title="Threat checks" about="When your opponent's move threatens something, the coach asks what. Click it if you see it, or just play your move.">
          <Switch label="Threat checks" on={coach.threatChecks} onChange={coach.actions.setThreatChecks} />
        </Row>
        <Row title="Comments">
          <select value={coach.coachMode} onChange={(e) => coach.actions.setCoachMode(e.target.value as CoachMode)} aria-label="Comments">
            <option value="key">At the moments that matter</option>
            <option value="all">On every move</option>
          </select>
        </Row>
      </Section>
      <Section title="Keyboard">
        <Row title="Shortcuts" about="The arrow keys step through moves on every board, F turns it round, and there are more. Press ? on any page to see them.">
          <Button icon="keys" onClick={showShortcuts}>Show the shortcuts</Button>
        </Row>
      </Section>
      <YourData />
      <SignedIn />
    </Page>
  )
}

interface Backups { folder: string; progress: string; keep: number; copies: { name: string; day: string; bytes: number }[] }

/** On a copy of the coach that's on a server: who this browser is signed in as, and a way to make it forget. On
 * your own computer there's no passcode, and this isn't shown. */
function SignedIn() {
  const [access, setAccess] = useState<Access | null>(null)
  useEffect(() => {
    void askAccess().then(setAccess)
  }, [])
  if (!access?.required) return null
  const signOut = () => {
    void fetch('/api/signout', { method: 'POST' }).finally(() => window.location.reload())
  }
  return (
    <Section title="This copy">
      <Row
        title="Feedback"
        about="Something that didn't work, or something you'd like: write a note to the person who looks after this copy. An answer shows there too."
      >
        <Button to="/settings/feedback">Write a note</Button>
      </Row>
      <Row
        title={access.name ? `Signed in as ${access.name}` : 'Signed in with the passcode'}
        about={
          access.name
            ? 'This copy of the coach is on a server, and your name is how it knows which progress is yours. Sign out to let someone else use this phone or computer, or on one that isn\'t yours.'
            : 'This copy of the coach is on a server, and this browser remembers its passcode. Sign out on a phone or computer that isn\'t yours.'
        }
      >
        <Button onClick={signOut}>Sign out</Button>
      </Row>
    </Section>
  )
}

/** Where the student's progress is kept, the copies made of it, and a copy to take away. */
function YourData() {
  const [backups, setBackups] = useState<Backups | null>(null)
  useEffect(() => {
    request<Backups>('/home/backups').then(setBackups, () => {})
  }, [])
  const latest = backups?.copies[0]
  return (
    <Section title="Your data">
      <Row
        title="A copy of everything"
        about="Your games, puzzles, ratings, courses and history in one zip file, to keep on another disk. To go back to a copy: close the coach, and unzip it over the progress folder. (How the app looks and sounds, and a half-played game, are kept by this browser instead.)"
      >
        <a className="btn plain medium" href="/api/home/backup" download>Download a copy</a>
      </Row>
      {backups && (
        <Row
          title="Copies made for you"
          about={
            latest
              ? `One a day, when the coach starts. The newest is from ${new Date(`${latest.day}T12:00`).toLocaleDateString('en-AU', { day: 'numeric', month: 'long' })}; the last ${backups.keep} are kept, in ${backups.folder}.`
              : `One a day, when the coach starts, in ${backups.folder}. The first is made the next time it starts.`
          }
        >
          <span className="muted">{backups.copies.length} {backups.copies.length === 1 ? 'copy' : 'copies'}</span>
        </Row>
      )}
    </Section>
  )
}
