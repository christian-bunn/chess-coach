import type { Aside, Walk, WalkStep } from './walk'

/** What's on the board: a step of the line, or what happens after a different move. */
export interface WalkView {
  /** The step whose move was played last, or null for none of them. */
  ply: number | null
  aside: Aside | null
}

/**
 * Why a solution works, a move at a time. Choosing a move shows it on the board; "Show it" beside a different move
 * plays that one out. `showing` says which of them is on the board now.
 */
export function Walkthrough({ walk, showing, onStep, onAside, title = 'Why it works' }: {
  walk: Walk
  showing: WalkView
  onStep: (step: WalkStep) => void
  onAside: (aside: Aside) => void
  title?: string
}) {
  return (
    <section className="walk" aria-label={title}>
      <h3>{title}</h3>
      <ol>
        {walk.steps.map((step) => {
          const current = showing.aside === null && showing.ply === step.ply
          const aside = step.aside
          return (
            <li key={step.ply} className={`${step.mine ? 'mine' : 'theirs'} ${current ? 'current' : ''}`}>
              <button
                type="button" className="walk-move" aria-current={current ? 'step' : undefined}
                aria-label={`Show the board after ${step.san}`} onClick={() => onStep(step)}
              >
                {step.san}
              </button>
              <div className="walk-text">
                <p onClick={() => onStep(step)}>{step.text}</p>
                {aside && (
                  <p className={`walk-aside ${showing.aside === aside ? 'current' : ''}`}>
                    {aside.text}{' '}
                    <button type="button" className="link" onClick={() => (showing.aside === aside ? onStep(step) : onAside(aside))}>
                      {showing.aside === aside ? 'Back to the solution' : 'Show it'}
                    </button>
                  </p>
                )}
              </div>
            </li>
          )
        })}
      </ol>
      {walk.result && <p className="walk-result">{walk.result}</p>}
    </section>
  )
}
