/** True in the Mac app. Decides the window buttons and how shortcuts are written. */
export function isMac(): boolean {
  return typeof navigator !== 'undefined' && /Mac/.test(navigator.userAgent)
}

/** A shortcut as this system writes it: "Ctrl+Shift+Y" becomes "⌘+Shift+Y" on a Mac. Both keys work there. */
export function keys(shortcut: string): string {
  return isMac() ? shortcut.replace(/^Ctrl\b/, '⌘') : shortcut
}
