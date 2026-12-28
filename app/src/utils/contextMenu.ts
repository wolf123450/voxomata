import { useCallsStore } from '@/stores/calls'
import { useUIStore, type MenuItem } from '@/stores/ui'
import { copyText } from './clipboard'
import { keys } from './platform'
import { useTranscript } from './transcript'

function insertAtCursor(el: HTMLInputElement | HTMLTextAreaElement, text: string) {
  const start = el.selectionStart ?? el.value.length
  const end = el.selectionEnd ?? el.value.length
  el.setRangeText(text, start, end, 'end')
  el.dispatchEvent(new Event('input', { bubbles: true }))
}

/** Builds the right-click menu for whatever was clicked. An empty list means "no custom menu". */
export function createContextMenuResolver() {
  const tr = useTranscript()
  const calls = useCallsStore()
  const ui = useUIStore()

  return function resolve(event: MouseEvent): MenuItem[] {
    const target = event.target as Element
    const selected = window.getSelection()?.toString() ?? ''
    const items: MenuItem[] = []

    const field = target.closest('input, textarea') as HTMLInputElement | HTMLTextAreaElement | null
    if (field && field.type !== 'range' && field.type !== 'checkbox') {
      const sel = field.value.substring(field.selectionStart ?? 0, field.selectionEnd ?? 0)
      if (sel) {
        items.push(
          { type: 'action', label: 'Cut', shortcut: keys('Ctrl+X'), callback: () => { copyText(sel); insertAtCursor(field, '') } },
          { type: 'action', label: 'Copy', shortcut: keys('Ctrl+C'), callback: () => { copyText(sel) } },
        )
      }
      items.push({
        type: 'action', label: 'Paste', shortcut: keys('Ctrl+V'),
        callback: async () => { try { insertAtCursor(field, await navigator.clipboard.readText()) } catch { ui.notify(`Paste with ${keys('Ctrl+V')} instead`, 'info') } },
      })
      return items
    }

    if (selected) items.push({ type: 'action', label: 'Copy selection', shortcut: keys('Ctrl+C'), callback: () => { copyText(selected) } })

    const msgEl = target.closest('[data-message-id]') as HTMLElement | null
    if (msgEl) {
      const m = tr.messages.value.find((x) => x.id === msgEl.getAttribute('data-message-id'))
      if (m && m.role !== 'notice') items.push({ type: 'action', label: 'Copy message', callback: () => tr.copyMessage(m) })
    }
    if (msgEl || target.closest('.transcript')) {
      if (tr.hasContent.value) {
        items.push(
          { type: 'action', label: 'Copy conversation', shortcut: keys('Ctrl+Shift+Y'), callback: () => tr.copyConversation('text') },
          { type: 'action', label: 'Copy conversation as Markdown', shortcut: keys('Ctrl+Shift+M'), callback: () => tr.copyConversation('markdown') },
        )
      }
    }

    const callEl = target.closest('[data-call-id]') as HTMLElement | null
    if (callEl) {
      const id = callEl.getAttribute('data-call-id')!
      items.push({ type: 'action', label: 'Open call', callback: () => { ui.showSettings(false); calls.open(id) } })
    }
    return items
  }
}
