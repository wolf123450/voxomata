<template>
  <TitleBar />
  <header class="appbar">
    <button type="button" class="icon-btn btn-ghost" :aria-label="ui.sidebarOpen ? 'Hide calls list' : 'Show calls list'" :aria-pressed="ui.sidebarOpen" :title="`Calls (${keys('Ctrl+B')})`" @click="ui.toggleSidebar()">
      <AppIcon :path="mdiMenu" :size="18" />
    </button>
    <span class="brand"><img :src="appIcon" width="22" height="22" alt="" /> Voxomata</span>
    <span v-if="engine.fake" class="fakebadge" title="Running against the fake engine">fake engine</span>
    <span v-else-if="engine.kind === 'mock'" class="fakebadge" title="No Tauri here: the page runs a built-in mock engine">mock engine</span>
    <span class="grow"></span>
    <button type="button" class="icon-btn btn-ghost" aria-label="Copy or export this conversation" title="Copy or export" @click="openCopyMenu">
      <AppIcon :path="mdiContentCopy" :size="17" />
    </button>
    <button type="button" class="icon-btn btn-ghost" :aria-label="`Theme: ${THEME_LABEL[ui.themePref]}. Click to change.`" :title="`Theme: ${THEME_LABEL[ui.themePref]}`" @click="ui.cycleTheme()">
      <AppIcon :path="themeIcon" :size="17" />
    </button>
    <button type="button" class="icon-btn btn-ghost" aria-label="Keyboard shortcuts" title="Keyboard shortcuts (F1)" @click="ui.helpOpen = true">
      <AppIcon :path="mdiKeyboardOutline" :size="17" />
    </button>
    <button type="button" class="icon-btn btn-ghost" :class="{ on: ui.view === 'settings' }" aria-label="Settings" :aria-pressed="ui.view === 'settings'" :title="`Settings (${keys('Ctrl+,')})`" @click="ui.toggleSettings()">
      <AppIcon :path="mdiCogOutline" :size="18" />
    </button>
    <button type="button" class="icon-btn btn-ghost agents-btn" :aria-label="`${ui.agentsOpen ? 'Hide' : 'Show'} agents panel${agents.blockedCount ? `, ${agents.blockedCount} blocked` : ''}`" :aria-pressed="ui.agentsOpen" :title="`Agents (${keys('Ctrl+J')})`" @click="ui.toggleAgents()">
      <AppIcon :path="mdiRobotOutline" :size="18" />
      <span v-if="agents.blockedCount" class="pip" aria-hidden="true">{{ agents.blockedCount }}</span>
    </button>
  </header>

  <UpdateBanner />

  <div class="body">
    <transition name="slide-l"><CallsSidebar v-if="ui.sidebarOpen" /></transition>
    <div v-if="narrowScrim" class="scrim" @click="closeOverlays"></div>
    <main class="content">
      <SettingsView v-if="ui.view === 'settings'" />
      <MainView v-else />
    </main>
    <transition name="slide-r"><AgentsPanel v-if="ui.agentsOpen && ui.view === 'main'" /></transition>
  </div>

  <HelpDialog />
  <Notification />
  <ContextMenu />
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  mdiMenu, mdiContentCopy, mdiKeyboardOutline, mdiCogOutline, mdiRobotOutline,
  mdiWeatherNight, mdiWhiteBalanceSunny, mdiThemeLightDark,
} from '@mdi/js'
import TitleBar from '@/components/TitleBar.vue'
import CallsSidebar from '@/components/CallsSidebar.vue'
import AgentsPanel from '@/components/AgentsPanel.vue'
import MainView from '@/components/MainView.vue'
import SettingsView from '@/components/SettingsView.vue'
import HelpDialog from '@/components/HelpDialog.vue'
import Notification from '@/components/Notification.vue'
import ContextMenu from '@/components/ContextMenu.vue'
import UpdateBanner from '@/components/UpdateBanner.vue'
import { useUIStore, type ThemePref } from '@/stores/ui'
import { useEngineStore } from '@/stores/engine'
import { useAgentsStore } from '@/stores/agents'
import { useAppUpdateStore } from '@/stores/appUpdate'
import { createTransport, isTauri } from '@/transport'
import { createUpdater } from '@/transport/updater'
import { syncWindowIcon } from '@/utils/windowIcon'
import { useShortcuts } from '@/utils/shortcuts'
import { keys } from '@/utils/platform'
import { useTranscript } from '@/utils/transcript'
import { createContextMenuResolver } from '@/utils/contextMenu'

const ui = useUIStore()
const engine = useEngineStore()
const agents = useAgentsStore()
const appUpdate = useAppUpdateStore()
const tr = useTranscript()
const resolveMenu = createContextMenuResolver()
useShortcuts()

const THEME_LABEL: Record<ThemePref, string> = { dark: 'Dark', light: 'Light', system: 'Follow system' }
const themeIcon = computed(() => (ui.themePref === 'dark' ? mdiWeatherNight : ui.themePref === 'light' ? mdiWhiteBalanceSunny : mdiThemeLightDark))
const appIcon = computed(() => (ui.theme === 'dark' ? '/icon-dark.svg' : '/icon.svg'))
watch(() => ui.theme, syncWindowIcon, { immediate: true })

// On a narrow window the side panels float over the content; a click outside closes them.
const narrow = window.matchMedia?.('(max-width: 820px)')
const isNarrow = ref(!!narrow?.matches)
narrow?.addEventListener?.('change', (e) => (isNarrow.value = e.matches))
const narrowScrim = computed(() => isNarrow.value && (ui.sidebarOpen || (ui.agentsOpen && ui.view === 'main')))
function closeOverlays() {
  ui.sidebarOpen = false
  ui.agentsOpen = false
}

function openCopyMenu(e: MouseEvent) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
  ui.showContextMenu(Math.max(8, r.right - 220), r.bottom + 4, [
    { type: 'action', label: 'Copy conversation', shortcut: keys('Ctrl+Shift+Y'), callback: () => tr.copyConversation('text') },
    { type: 'action', label: 'Copy as Markdown', shortcut: keys('Ctrl+Shift+M'), callback: () => tr.copyConversation('markdown') },
    { type: 'separator' },
    { type: 'action', label: 'Export to a file…', callback: () => tr.exportConversation() },
  ])
}

onMounted(async () => {
  ui.initTheme()
  if (narrow?.matches) closeOverlays()

  document.addEventListener('contextmenu', (e) => {
    const items = resolveMenu(e)
    if (items.length > 0) {
      e.preventDefault()
      ui.showContextMenu(e.clientX, e.clientY, items)
    } else if (isTauri && import.meta.env.PROD) {
      e.preventDefault() // no browser menu in the packaged app
    }
  })

  // Apart from the engine, so that an update can still repair an engine that does not start.
  appUpdate.init(createUpdater()).catch((e) => console.warn('[update]', e))

  try {
    await engine.init(createTransport())
  } catch (e) {
    engine.crash = { code: null, stderr: [String(e)] }
  }
})
</script>

<style scoped>
.appbar { display: flex; align-items: center; gap: 4px; height: 44px; padding: 0 10px; background: var(--bg-secondary); border-bottom: 1px solid var(--border-color); flex-shrink: 0; }
.brand { display: inline-flex; align-items: center; gap: 8px; margin-left: 6px; font-weight: 600; font-size: 14px; letter-spacing: 0.01em; }
.fakebadge { margin-left: 8px; padding: 1px 9px; border-radius: 10px; font-size: 11px; font-weight: 600; color: var(--warning-color); background: var(--warning-soft); }
.grow { flex: 1; }
.appbar .icon-btn { padding: 8px; position: relative; }
.appbar .icon-btn.on { background: var(--accent-soft); color: var(--accent-color); }
.pip { position: absolute; top: 1px; right: 0; min-width: 16px; height: 16px; padding: 0 4px; border-radius: 8px; background: var(--warning-color); color: #1a1200; font-size: 10.5px; font-weight: 700; display: grid; place-items: center; }

.body { flex: 1; min-height: 0; display: flex; position: relative; }
.content { flex: 1; min-width: 0; display: flex; flex-direction: column; min-height: 0; }

.slide-l-enter-active, .slide-l-leave-active, .slide-r-enter-active, .slide-r-leave-active { transition: transform var(--transition-normal), opacity var(--transition-normal); }
.slide-l-enter-from, .slide-l-leave-to { transform: translateX(-24px); opacity: 0; }
.slide-r-enter-from, .slide-r-leave-to { transform: translateX(24px); opacity: 0; }

.scrim { display: none; }
@media (max-width: 820px) {
  .body > :deep(.sidebar), .body > :deep(.panel) { position: absolute; top: 0; bottom: 0; z-index: 30; box-shadow: var(--shadow-lg); }
  .body > :deep(.sidebar) { left: 0; }
  .body > :deep(.panel) { right: 0; }
  .scrim { display: block; position: absolute; inset: 0; z-index: 20; background: rgba(0, 0, 0, 0.4); }
  .fakebadge { display: none; }
}
</style>
