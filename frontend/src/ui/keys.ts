/** Whether a key press belongs to a text box or a menu, so it isn't a shortcut. */
export function isTyping(e: KeyboardEvent): boolean {
  const target = e.target as HTMLElement
  return ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable || e.metaKey || e.ctrlKey || e.altKey
}
