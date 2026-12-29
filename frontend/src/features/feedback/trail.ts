// The pages just visited, the latest last. They go with a note of feedback, so that whoever reads it knows where the
// trouble was: by the time someone is writing the note, they've left the page it's about.
const KEPT = 6
const LONGEST = 200 // of an address (backend/app/feedback.py)

let pages: string[] = []

export function visited(address: string) {
  if (address.startsWith('/settings/feedback') || pages[pages.length - 1] === address) return
  pages = [...pages, address.slice(0, LONGEST)].slice(-KEPT)
}

export const trail = (): string[] => pages
