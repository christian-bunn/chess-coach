import { useState, type ReactNode } from 'react'
import { setSoundsOn, soundsOn } from '../../board/sounds'
import { BOARD_THEMES, setPrefs, usePrefs } from '../../prefs'
import { useApp } from '../../state'
import { Page, Section, Tabs } from '../../ui'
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
        <Row title="Coordinates" about="Letters and numbers along the edge of the board."><Switch label="Coordinates" on={prefs.coordinates} onChange={(coordinates) => setPrefs({ coordinates })} /></Row>
        <Row title="Show where a piece can go" about="Dots on the squares when you pick a piece up."><Switch label="Show where a piece can go" on={prefs.legalMoves} onChange={(legalMoves) => setPrefs({ legalMoves })} /></Row>
      </Section>
      <Section title="Sound">
        <Row title="Board sounds"><Switch label="Board sounds" on={sounds} onChange={(on) => { setSoundsOn(on); setSounds(on) }} /></Row>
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
        <Row title="Comments">
          <select value={coach.coachMode} onChange={(e) => coach.actions.setCoachMode(e.target.value as CoachMode)} aria-label="Comments">
            <option value="key">At the moments that matter</option>
            <option value="all">On every move</option>
          </select>
        </Row>
      </Section>
    </Page>
  )
}
