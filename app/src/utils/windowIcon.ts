import { isTauri } from '@/transport'

/** Gives the window (taskbar, Alt+Tab) the icon of the app's theme. Does nothing in a browser. */
export async function syncWindowIcon(theme: 'dark' | 'light') {
  if (!isTauri) return
  try {
    const { invoke } = await import('@tauri-apps/api/core')
    await invoke('set_window_icon', { dark: theme === 'dark' })
  } catch (e) {
    console.warn('[icon]', e)
  }
}
