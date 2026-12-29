import { useState } from 'react'
import { BEST_ARROW } from '../../board/arrows'
import { BoardStage } from '../../board/BoardStage'
import { gameFrom, squaresOf, toMove } from '../../board/game'
import { Button, Callout, Chip, Empty, Icon, Page, ProgressBar } from '../../ui'
import type * as api from './api'
import { count, isMine, label, runAddress } from './lines'
import { Story } from './Run'
import { useKeys } from './useKeys'

const ASKED = 10
/** A line's first moves are the opening itself, the same in every line: nothing to ask about. That's the moves to the
 * position on the course's card, and never fewer than the student's first two. */
const OWN_MOVES_FIRST = 2
/** From any one line, to begin with: the quiz is across the course. */
const FROM_A_LINE = 2

/** A position to ask about: the one before move `at` of a line, which is the student's. */
export interface Question {
  line: api.CourseLine
  at: number
}

/** Every position in the lines the student has learned where it's their move, each once however many lines go
 * through it. */
export function questionsOf(course: api.Course): Question[] {
  const seen = new Set<string>()
  const found: Question[] = []
  for (const line of course.lines) {
    if (!line.progress) continue
    for (let at = 0; at < line.moves.length; at++) {
      if (!isMine(course, at) || Math.floor(at / 2) < OWN_MOVES_FIRST || at < course.position.length) continue
      // The position, not the moves that led to it, and not the move counters.
      const position = gameFrom(line.moves.slice(0, at)).fen().split(' ').slice(0, 4).join(' ')
      if (seen.has(position)) continue
      seen.add(position)
      found.push({ line, at })
    }
  }
  return found
}

/** Some of them, in no order, from as many different lines as there are. */
export function pick(all: Question[], wanted = ASKED, random: () => number = Math.random): Question[] {
  const mixed = all.map((q) => ({ q, roll: random() })).sort((a, b) => a.roll - b.roll).map(({ q }) => q)
  const taken = new Map<string, number>()
  const first = mixed.filter((q) => {
    const n = taken.get(q.line.id) ?? 0
    taken.set(q.line.id, n + 1)
    return n < FROM_A_LINE
  })
  const rest = mixed.filter((q) => !first.includes(q))
  return [...first, ...rest].slice(0, wanted)
}

/** Ten positions from the lines the student has learned, one move each. It's practice: nothing is rescheduled. */
export function Quiz({ course }: { course: api.Course }) {
  const home = `/learn/courses/${course.id}`
  // Chosen once: a line being put back to new while the quiz is up shouldn't change what's asked.
  const [asked, setAsked] = useState(() => pick(questionsOf(course)))
  const [at, setAt] = useState(0)
  const [answer, setAnswer] = useState<{ uci: string; san: string; right: boolean } | null>(null)
  const [missed, setMissed] = useState<Question[]>([])
  // At the end, a missed position being looked at again.
  const [look, setLook] = useState<Question | null>(null)
  const over = at >= asked.length
  const q = over ? null : asked[at]
  const them = course.side === 'white' ? 'Black' : 'White'

  const next = () => {
    setAnswer(null)
    setAt((n) => n + 1)
  }
  const again = () => {
    setAsked(pick(questionsOf(course)))
    setAt(0)
    setAnswer(null)
    setMissed([])
    setLook(null)
  }
  useKeys(answer ? next : null)

  if (asked.length === 0) {
    return (
      <Page title="Quick quiz" back={{ to: home, label: 'Course' }}>
        <Empty icon="bolt" title="Nothing to ask yet" action={<Button variant="primary" to={home}>See the course</Button>}>
          The quiz asks about lines you've learned. Learn one or two first.
        </Empty>
      </Page>
    )
  }

  const move = (uci: string) => {
    if (!q || answer) return
    const right = uci === q.line.moves[q.at]
    const san = right ? q.line.sans[q.at] : gameFrom(q.line.moves.slice(0, q.at)).move(toMove(uci)).san
    setAnswer({ uci, san, right })
    if (!right) setMissed((all) => [...all, q])
  }

  // What's on the board: the position asked about; once it's answered rightly, the move played; at the end, the
  // course's own position, or a missed one with its move drawn.
  const shown = q ?? look
  const played = shown && (answer?.right ?? false)
  const moves = shown ? shown.line.moves.slice(0, shown.at + (played ? 1 : 0)) : course.position
  const last = moves.at(-1)
  const right = shown && !played && (answer || look) ? squaresOf(shown.line.moves[shown.at]) : null
  const lines = [...new Set(missed.map((m) => m.line.id))]
  return (
    <BoardStage
      title="Quick quiz"
      meta={<span>{course.name}{!over && ` · ${at + 1} of ${asked.length}`}</span>}
      back={{ to: home, label: 'Course' }}
      taken={false}
      flipKey={`quiz ${course.id}`}
      board={{
        game: gameFrom(moves), orientation: course.side, userColor: course.side === 'white' ? 'w' : 'b',
        interactive: q !== null && answer === null, lastMove: last ? squaresOf(last) : null, badge: null,
        arrows: right ? [{ startSquare: right.from, endSquare: right.to, color: BEST_ARROW }] : [],
        marks: q && answer && !answer.right ? { [answer.uci.slice(2, 4)]: 'bad' } : undefined,
        onMove: move,
      }}
    >
      <div className="courses-run">
        <header className="courses-run-head">
          <Chip tone="info">Quick quiz</Chip>
          <ProgressBar value={(at + (answer ? 1 : 0)) / asked.length} label="How far through the quiz" tone={over ? 'good' : 'accent'} />
          {!over && <span className="muted">{at + 1} of {asked.length}</span>}
        </header>
        <div className="courses-run-body">
          {q ? (
            <>
              {answer === null ? (
                <p className="courses-prompt">
                  {them} played <strong>{label(q.at - 1, q.line.sans[q.at - 1])}</strong>. What's your move?
                </p>
              ) : answer.right ? (
                <Story line={q.line} at={q.at}><Icon name="check" /> </Story>
              ) : (
                <>
                  <Callout tone="bad" title={`${answer.san} isn't the course's move here`}>
                    <p>It's drawn on the board.</p>
                  </Callout>
                  <Story line={q.line} at={q.at} />
                </>
              )}
              {answer && (
                <div className="courses-actions">
                  <Button variant="primary" icon="forward" onClick={next}>{at + 1 === asked.length ? 'See how it went' : 'Next'}</Button>
                  <Button icon="eye" to={runAddress(course.id, q.line.id, 'learn')} title={`Go through "${q.line.title}" with the moves shown`}>
                    See the whole line
                  </Button>
                </div>
              )}
            </>
          ) : (
            <>
              <div className={`courses-result ${missed.length === 0 ? 'good' : ''}`}>
                <Icon name={missed.length === 0 ? 'star' : 'bolt'} size={28} />
                <div>
                  <h2>{asked.length - missed.length} of {asked.length}</h2>
                  <p>
                    {missed.length === 0
                      ? 'Every one from memory.'
                      : `Here ${missed.length === 1 ? 'is the one' : 'are the ones'} to go over. Playing ${lines.length === 1 ? 'its line' : 'their lines'} through once more is what fixes ${missed.length === 1 ? 'it' : 'them'}.`}
                  </p>
                </div>
              </div>
              {missed.map((m) => (
                <Story key={`${m.line.id} ${m.at}`} line={m.line} at={m.at} quiet onShow={() => setLook(m)} />
              ))}
              <div className="courses-actions">
                {lines.length > 0 && (
                  <Button variant="primary" icon="refresh" to={runAddress(course.id, lines[0], 'review', { lines: lines.slice(1) })}>
                    Practise {lines.length === 1 ? 'that line' : `those ${count(lines.length, 'line')}`}
                  </Button>
                )}
                <Button variant={lines.length > 0 ? 'plain' : 'primary'} icon="bolt" onClick={again}>Another round</Button>
                <Button to={home}>Back to the course</Button>
              </div>
            </>
          )}
        </div>
      </div>
    </BoardStage>
  )
}
