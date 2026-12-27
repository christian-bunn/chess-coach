/** What a key does to a square's name as it's typed: "" before anything, "e" half way, "e4" when it's all there. A letter
 * starts the name again, so a slip can just be typed over. Null: the key has nothing to do here. */
export function typeKey(typed: string, key: string): string | null {
  const letter = halfTyped(typed)
  if (/^[a-h]$/.test(key)) return key
  if (/^[1-8]$/.test(key)) return letter && letter + key
  if (key === 'Backspace') return letter && ''
  return null
}

/** The letter that's waiting for its number, if there is one. */
export const halfTyped = (typed: string): string | null => (typed.length === 1 ? typed : null)
