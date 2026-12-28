import { useEffect, useRef, type ReactNode } from 'react'
import { Button } from './index'

// The keys there are, by where they work. Kept true by hand: a key added to a page is added here.
const GROUPS: { title: string; keys: [ReactNode, string][] }[] = [
  {
    title: 'Any board',
    keys: [
      [<><kbd>←</kbd> <kbd>→</kbd></>, 'Back and forward through the moves, while you’re solving or playing too'],
      [<><kbd>↑</kbd> <kbd>↓</kbd></>, 'The first and the last position (Home and End do the same)'],
      [<kbd>F</kbd>, 'Turn the board round. It stays that way for this game, puzzle or page'],
      [<>Right-click, drag</>, 'Draw an arrow. Hold Shift for red, Alt for blue, Ctrl for yellow'],
      [<>Right-click</>, 'Circle a square. A click on the board clears them'],
    ],
  },
  {
    title: 'Everywhere',
    keys: [
      [<><kbd>Enter</kbd> <kbd>Space</kbd></>, 'The main button: start, next, try again'],
      [<kbd>?</kbd>, 'This list'],
      [<kbd>Esc</kbd>, 'Close it'],
    ],
  },
  {
    title: 'Puzzles and your mistakes',
    keys: [
      [<kbd>H</kbd>, 'A hint: the idea, then the piece, then the move'],
      [<kbd>S</kbd>, 'Show the solution'],
      [<kbd>R</kbd>, 'Try it again, once it’s over'],
      [<kbd>Enter</kbd>, 'The next puzzle. While a solution is playing, skip to its end'],
      [<>Calculate first</>, 'Type each move as two squares (g6 e7), Backspace takes one back, Enter checks the line. H and F are squares while you enter it'],
    ],
  },
  {
    title: 'Safe or not, and Is there a tactic',
    keys: [
      [<><kbd>S</kbd> <kbd>L</kbd></>, 'Safe or not: it’s safe, or it loses something'],
      [<><kbd>S</kbd> <kbd>N</kbd></>, 'Is there a tactic: there’s something, or nothing special'],
    ],
  },
  {
    title: 'Playing a bot',
    keys: [
      [<>Move early</>, 'A move made while your opponent is thinking is played the moment it’s your turn, if it’s still possible'],
      [<>Right-click</>, 'Call that move off (so does a click on an empty square)'],
    ],
  },
  {
    title: 'Game review',
    keys: [
      [<kbd>Enter</kbd>, 'From the summary: go through the game from its first move'],
      [<><kbd>N</kbd> <kbd>P</kbd></>, 'The next and the previous mistake of yours'],
      [<kbd>B</kbd>, 'The best move on the board in place of the one played, and back'],
      [<><kbd>S</kbd> <kbd>R</kbd></>, 'While trying a move again: show the best move, or have another go'],
    ],
  },
  {
    title: 'Analysis board',
    keys: [
      [<kbd>L</kbd>, 'The engine on or off'],
      [<kbd>X</kbd>, 'What the other side is threatening'],
      [<kbd>Space</kbd>, 'Play the engine’s best move'],
      [<kbd>W</kbd>, 'Ask why not a move: the next move you make is the question'],
    ],
  },
  {
    title: 'Courses, lessons, endgames and wins that got away',
    keys: [
      [<kbd>H</kbd>, 'A hint: the piece first, then the move'],
      [<><kbd>1</kbd> to <kbd>9</kbd></>, 'Choose an answer'],
    ],
  },
  {
    title: 'Board vision',
    keys: [
      [<><kbd>a</kbd>–<kbd>h</kbd>, <kbd>1</kbd>–<kbd>8</kbd></>, 'A square, instead of tapping it: its letter, then its number. For a move, where from, then where to'],
      [<><kbd>←</kbd> <kbd>→</kbd></>, 'Light or dark: the first or the second answer. Follow the moves: step through the line once you’ve answered'],
      [<kbd>R</kbd>, 'Follow the moves: hear the moves again, with the coach’s voice on'],
      [<kbd>Backspace</kbd>, 'Take back a letter you’ve typed'],
      [<kbd>Esc</kbd>, 'Take back a typed letter, or stop the run without saving it'],
    ],
  },
]

let open: (() => void) | null = null
/** Show the list of keys, from a button. */
export const showShortcuts = () => open?.()

/** The list of keyboard shortcuts, on ? from any page. While it's open the page behind takes no keys (ui/keys.ts). */
export function Shortcuts() {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const show = () => dialog.current && !dialog.current.open && dialog.current.showModal()
    open = show
    const pressed = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement
      if (e.key !== '?' || e.metaKey || e.ctrlKey || e.altKey) return
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable) return
      e.preventDefault()
      e.stopPropagation()
      if (dialog.current?.open) dialog.current.close()
      else show()
    }
    window.addEventListener('keydown', pressed, true)
    return () => {
      open = null
      window.removeEventListener('keydown', pressed, true)
    }
  }, [])
  return (
    <dialog
      ref={dialog} className="shortcuts" aria-label="Keyboard shortcuts"
      // A click on the dimmed page around it closes it.
      onClick={(e) => e.target === dialog.current && dialog.current?.close()}
    >
      <div className="shortcuts-inside">
        <header>
          <h2>Keyboard shortcuts</h2>
          <Button variant="quiet" icon="cross" aria-label="Close" onClick={() => dialog.current?.close()} />
        </header>
        <div className="shortcuts-groups">
          {GROUPS.map((group) => (
            <section key={group.title}>
              <h3>{group.title}</h3>
              <dl>
                {group.keys.map(([keys, what]) => (
                  <div key={what}>
                    <dt>{keys}</dt>
                    <dd>{what}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </div>
    </dialog>
  )
}
