import { onBeforeUnmount, onMounted } from 'vue'
import { useEngineStore } from '@/stores/engine'
import { useSessionStore } from '@/stores/session'
import { useUIStore } from '@/stores/ui'
import { useTranscript } from './transcript'

export const SHORTCUTS: { keys: string; label: string }[] = [
  { keys: 'Ctrl+Shift+Space', label: 'Start or end the call' },
  { keys: 'Esc', label: 'Stop speaking, or close the open session' },
  { keys: 'Ctrl+,', label: 'Open or close settings' },
  { keys: 'Ctrl+Shift+Y', label: 'Copy the conversation as text' },
  { keys: 'Ctrl+Shift+M', label: 'Copy the conversation as Markdown' },
  { keys: 'Ctrl+B', label: 'Show or hide the calls list' },
  { keys: 'Ctrl+J', label: 'Show or hide the agents panel' },
  { keys: 'F1', label: 'Show this list' },
]

export function useShortcuts() {
  const engine = useEngineStore()
  const ui = useUIStore()
  const session = useSessionStore()
  const tr = useTranscript()

  function onKey(e: KeyboardEvent) {
    const ctrl = e.ctrlKey || e.metaKey
    const k = e.key.toLowerCase()

    if (e.key === 'Escape') {
      if (ui.menu) return // the context menu handles it
      if (ui.helpOpen) { ui.helpOpen = false; e.preventDefault(); return }
      if (engine.state === 'speaking') { engine.stopSpeaking(); e.preventDefault() }
      else if (session.id && ui.view === 'main' && !(e.target as Element).closest?.('input, textarea')) { session.close(); e.preventDefault() }
      return
    }
    if (e.key === 'F1') { ui.helpOpen = !ui.helpOpen; e.preventDefault(); return }
    if (!ctrl) return

    if (e.shiftKey && e.code === 'Space') { engine.toggleCall(); e.preventDefault() }
    else if (!e.shiftKey && k === ',') { ui.toggleSettings(); e.preventDefault() }
    else if (e.shiftKey && k === 'y') { tr.copyConversation('text'); e.preventDefault() }
    else if (e.shiftKey && k === 'm') { tr.copyConversation('markdown'); e.preventDefault() }
    else if (!e.shiftKey && k === 'b') { ui.toggleSidebar(); e.preventDefault() }
    else if (!e.shiftKey && k === 'j') { ui.toggleAgents(); e.preventDefault() }
  }

  onMounted(() => window.addEventListener('keydown', onKey))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
}
