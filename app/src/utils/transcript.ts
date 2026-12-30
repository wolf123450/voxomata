import { computed } from 'vue'
import type { Message } from '@/types'
import { useCallsStore } from '@/stores/calls'
import { useConversationStore } from '@/stores/conversation'
import { useSessionStore } from '@/stores/session'
import { useUIStore } from '@/stores/ui'
import { copyText } from './clipboard'
import { fileSafe, formatDateTime, messagesToMarkdown, messagesToText, messageToText } from './format'
import { saveTextFile } from './files'

/** What the user is looking at (a session, the live call or an old one) and the ways to copy or export it. */
export function useTranscript() {
  const calls = useCallsStore()
  const conv = useConversationStore()
  const session = useSessionStore()
  const ui = useUIStore()

  const messages = computed<Message[]>(() => (session.id ? session.messages : calls.isViewingOld ? calls.viewing?.messages ?? [] : conv.messages))

  const meta = computed(() => {
    if (session.id) return { title: session.shownAgent?.name || 'Session', startedAt: session.shownAgent?.started_at }
    if (calls.isViewingOld) {
      const s = calls.viewingSummary
      return { title: s?.title || 'Past call', startedAt: calls.viewing?.started_at ?? s?.started_at }
    }
    const s = calls.items.find((c) => c.id === conv.liveCallId)
    const first = conv.messages[0]
    return { title: s?.title || 'Live call', startedAt: s?.started_at ?? first?.time }
  })

  const hasContent = computed(() => messages.value.some((m) => m.text.trim()))

  async function copyConversation(kind: 'text' | 'markdown') {
    if (!hasContent.value) return ui.notify('Nothing to copy yet', 'info')
    const text = kind === 'markdown' ? messagesToMarkdown(messages.value, meta.value) : messagesToText(messages.value, meta.value)
    const ok = await copyText(text)
    ui.notify(ok ? (kind === 'markdown' ? 'Conversation copied as Markdown' : 'Conversation copied') : 'Could not copy', ok ? 'success' : 'error')
  }

  async function copyMessage(m: Message) {
    const ok = await copyText(messageToText(m))
    ui.notify(ok ? 'Message copied' : 'Could not copy', ok ? 'success' : 'error', 1800)
  }

  async function exportConversation() {
    if (!hasContent.value) return ui.notify('Nothing to export yet', 'info')
    try {
      const day = meta.value.startedAt ? formatDateTime(meta.value.startedAt).split(',').slice(0, 2).join('') : ''
      const name = `${fileSafe(`${meta.value.title} ${day}`)}.md`
      const where = await saveTextFile(name, messagesToMarkdown(messages.value, meta.value))
      if (where) ui.notify('Conversation exported', 'success')
    } catch (e) {
      ui.notify(`Could not export: ${e}`, 'error', 5000)
    }
  }

  return { messages, meta, hasContent, copyConversation, copyMessage, exportConversation }
}
