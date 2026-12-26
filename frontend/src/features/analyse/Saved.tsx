import { useMemo, useState } from 'react'
import { Link } from '../../router'
import { Button } from '../../ui'
import { rewritten } from './line'

const KEY = 'chess-coach.analyses'

/** A board to come back to: its whole address, moves and all, under a name. */
interface Kept {
  name: string
  to: string
}

function read(): Kept[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(kept) ? kept.filter((k) => typeof k?.name === 'string' && typeof k?.to === 'string') : []
  } catch {
    return []
  }
}

/** Boards the student has put aside. They're kept in this browser. */
export function Saved({ address, suggested, empty }: {
  /** Where the board is now. */
  address: string
  /** A name for it, until they give it one. */
  suggested: string
  /** Nothing on the board worth keeping. */
  empty: boolean
}) {
  const [kept, setKept] = useState(read)
  const here = useMemo(() => new Set(kept.filter((k) => rewritten(k.to) === address)), [kept, address])
  const [name, setName] = useState('')
  const [failed, setFailed] = useState(false)
  const change = (make: (all: Kept[]) => Kept[]) => {
    // Read again first: another tab may have added to it.
    const next = make(read())
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
    } catch {
      setFailed(true)
      return
    }
    setFailed(false)
    setKept(next)
  }
  return (
    <details className="analyse-saved">
      <summary>Saved boards{kept.length > 0 && ` (${kept.length})`}</summary>
      {!empty && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            change((all) => [{ name: name.trim() || suggested, to: address }, ...all.filter((k) => rewritten(k.to) !== address)])
            setName('')
          }}
        >
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder={suggested} maxLength={80} aria-label="A name for this board" />
          <Button type="submit" size="small" icon="save">Save this board</Button>
        </form>
      )}
      {failed && <p className="muted" role="status">This browser wouldn’t save it.</p>}
      {kept.length === 0 ? (
        <p className="muted">Save a board to come back to it later, with all its moves.</p>
      ) : (
        <ul>
          {kept.map((k) => (
            <li key={k.to}>
              <Link to={k.to} aria-current={here.has(k) || undefined}>{k.name}</Link>
              <Button
                size="small" variant="quiet" icon="trash" aria-label={`Delete ${k.name}`} title="Delete"
                onClick={() => change((all) => all.filter((other) => other.to !== k.to))}
              />
            </li>
          ))}
        </ul>
      )}
    </details>
  )
}
