/** An arrow for a move that was, or could be, played. */
export const MOVE_ARROW = 'rgba(92, 156, 224, 0.92)'
/** An arrow for the move to play: the engine's best, a hint, a course's move. */
export const BEST_ARROW = 'rgba(63, 168, 116, 0.92)'
/** An arrow for something to watch out for. */
export const THREAT_ARROW = 'rgba(214, 69, 64, 0.88)'

// The moves a question offers are each drawn in a colour of their own, with the answer's number on the square the
// move goes to. None of them is the green, red or blue that already mean something on a board.
const CHOICES = ['150, 96, 235', '236, 138, 30', '22, 160, 168', '226, 86, 160']
/** The colour of the answer at `index`: on its number, and on the board. */
export const choiceColour = (index: number) => `rgb(${CHOICES[index % CHOICES.length]})`
export const choiceArrow = (index: number) => `rgba(${CHOICES[index % CHOICES.length]}, 0.94)`
/** An arrow for a move that's been tried and ruled out. */
export const SPENT_ARROW = 'rgba(122, 118, 130, 0.62)'
