/** Whether a key press belongs to a text box or a menu, so it isn't a shortcut. While a dialog is open (the list of
 * shortcuts, say) no key is a shortcut of the page behind it. */
export function isTyping(e: KeyboardEvent): boolean {
  const target = e.target as HTMLElement
  return (
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable || e.metaKey || e.ctrlKey || e.altKey ||
    document.querySelector('dialog[open]') !== null
  )
}
