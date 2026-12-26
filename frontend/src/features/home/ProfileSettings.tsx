import { useEffect, useState, type ReactNode } from 'react'
import { Failed, Loading, Section, Tabs } from '../../ui'
import { homeApi, type Profile, type ProfileOptions } from './api'

function Row({ title, about, children }: { title: string; about: string; children: ReactNode }) {
  return (
    <div className="setting-row">
      <div>
        <strong>{title}</strong>
        <p className="muted">{about}</p>
      </div>
      {children}
    </div>
  )
}

/** For the Settings page: the answers from setup, saved as they're changed. */
export function ProfileSettings() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [options, setOptions] = useState<ProfileOptions | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setError(null)
    homeApi.profile().then(
      (found) => {
        setProfile(found.profile)
        setOptions(found.options)
      },
      (e: Error) => setError(e.message),
    )
  }
  useEffect(load, [])

  const save = (answer: Partial<Profile>) => {
    if (!profile) return
    const before = profile
    setProfile({ ...profile, ...answer })
    setError(null)
    homeApi.saveProfile(answer).catch((e: Error) => {
      setProfile(before)
      setError(e.message)
    })
  }

  return (
    <Section title="Your practice">
      {error && <Failed error={error} onRetry={profile ? undefined : load} />}
      {!profile || !options ? !error && <Loading /> : (
        <div>
          <Row title="What you want most" about="The daily plan leans towards it.">
            <select value={profile.focus} onChange={(e) => save({ focus: e.target.value })} aria-label="What you want most">
              {options.focuses.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </Row>
          <Row title="Minutes a day" about="Today's plan changes to fit. Anything you've finished stays.">
            <Tabs
              label="Minutes a day" value={String(profile.minutes)} onChange={(m) => save({ minutes: Number(m) })}
              options={options.minutes.map((m) => ({ id: String(m), label: m }))}
            />
          </Row>
          <Row title="Days a week" about="Your weekly goal. It's there to help, so set one you'll enjoy.">
            <Tabs
              label="Days a week" value={String(profile.days)} onChange={(d) => save({ days: Number(d) })}
              options={options.days.map((d) => ({ id: String(d), label: d }))}
            />
          </Row>
          <Row title="Your level" about="How the plan chooses between basics and harder things. It doesn't change your ratings.">
            <select value={profile.level} onChange={(e) => save({ level: e.target.value })} aria-label="Your level">
              {options.levels.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </Row>
        </div>
      )}
    </Section>
  )
}
