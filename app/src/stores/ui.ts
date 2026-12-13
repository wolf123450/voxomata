import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export type ThemePref = 'dark' | 'light' | 'system'
export type MenuItem =
  | { type: 'action'; label: string; shortcut?: string; danger?: boolean; callback: () => void }
  | { type: 'separator' }
  | { type: 'disabled'; label: string }

const PREFIX = 'claudevoice_'

function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(PREFIX + key)
    return raw === null ? fallback : (JSON.parse(raw) as T)
  } catch {
    return fallback
  }
}
function save(key: string, value: unknown) {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    /* storage may be unavailable */
  }
}

export const useUIStore = defineStore('ui', () => {
  const themePref = ref<ThemePref>(load<ThemePref>('theme', 'dark'))
  const systemDark = ref(true)
  const sidebarOpen = ref<boolean>(load('sidebar', true))
  const agentsOpen = ref<boolean>(load('agents', true))
  const view = ref<'main' | 'settings'>('main')
  const helpOpen = ref(false)

  const theme = computed<'dark' | 'light'>(() =>
    themePref.value === 'system' ? (systemDark.value ? 'dark' : 'light') : themePref.value,
  )

  function applyTheme() {
    document.documentElement.setAttribute('data-theme', theme.value)
  }

  function initTheme() {
    if (typeof window !== 'undefined' && window.matchMedia) {
      const mq = window.matchMedia('(prefers-color-scheme: dark)')
      systemDark.value = mq.matches
      mq.addEventListener?.('change', (e) => {
        systemDark.value = e.matches
        applyTheme()
      })
    }
    applyTheme()
  }

  function setTheme(p: ThemePref) {
    themePref.value = p
    save('theme', p)
    applyTheme()
  }

  function cycleTheme() {
    const order: ThemePref[] = ['dark', 'light', 'system']
    setTheme(order[(order.indexOf(themePref.value) + 1) % order.length])
  }

  function toggleSidebar() {
    sidebarOpen.value = !sidebarOpen.value
    save('sidebar', sidebarOpen.value)
  }
  function toggleAgents() {
    agentsOpen.value = !agentsOpen.value
    save('agents', agentsOpen.value)
  }
  function showSettings(on = true) {
    view.value = on ? 'settings' : 'main'
  }
  function toggleSettings() {
    view.value = view.value === 'settings' ? 'main' : 'settings'
  }

  // Notifications
  const notification = ref<{ message: string; type: 'success' | 'error' | 'info' | 'warning' } | null>(null)
  let notifyTimer: ReturnType<typeof setTimeout> | undefined
  function notify(message: string, type: 'success' | 'error' | 'info' | 'warning' = 'info', duration = 3000) {
    notification.value = { message, type }
    clearTimeout(notifyTimer)
    if (duration > 0) notifyTimer = setTimeout(() => (notification.value = null), duration)
  }
  function hideNotification() {
    notification.value = null
  }

  // Context menu
  const menu = ref<{ x: number; y: number; items: MenuItem[] } | null>(null)
  function showContextMenu(x: number, y: number, items: MenuItem[]) {
    menu.value = { x, y, items }
  }
  function hideContextMenu() {
    menu.value = null
  }

  return {
    themePref, theme, sidebarOpen, agentsOpen, view, helpOpen,
    initTheme, setTheme, cycleTheme, toggleSidebar, toggleAgents, showSettings, toggleSettings,
    notification, notify, hideNotification, menu, showContextMenu, hideContextMenu,
  }
})
