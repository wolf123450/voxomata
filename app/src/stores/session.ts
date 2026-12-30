import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import type { Agent, EngineMessage, Message, SessionItem } from '@/types'
import { sendToEngine } from '@/utils/link'
import { load, save } from '@/utils/storage'
import { useAgentsStore } from './agents'
import { useUIStore } from './ui'

/** The session that is open to read along. The engine sends its last part, and then what is new. */
export const useSessionStore = defineStore('session', () => {
  const id = ref<string | null>(null)
  const last = ref<Agent | null>(null) // what the list said about it, for when it is not listed any more
  const items = ref<SessionItem[]>([])
  const more = ref(false)
  const loading = ref(false)
  const loadingOlder = ref(false)
  const problem = ref<string | null>(null)
  const startedHere = ref(false)
  const canSend = ref(true)
  const query = ref('')
  const steps = ref<boolean>(load('session_steps', true))
  watch(steps, (v) => save('session_steps', v))
  const drafts = ref<Record<string, string>>({})
  const sending = ref<Record<string, boolean>>({})
  const sendProblem = ref<Record<string, string | null>>({})

  const agents = useAgentsStore()
  const agent = computed(() => agents.items.find((a) => a.id === id.value) ?? null)
  const shownAgent = computed(() => agent.value ?? last.value)
  watch(agent, (a) => { if (a) last.value = a })

  const shown = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    return items.value.filter((i) => {
      // A question or a plan is what the session says, not only a step.
      if (i.role === 'tool' && !steps.value && !i.questions?.length && !i.plan) return false
      if (!words.length) return true
      const text = [i.text, i.name, i.about, i.input, i.output].join(' ').toLowerCase()
      return words.every((w) => text.includes(w))
    })
  })

  /** What was said, for copying and exporting. */
  const messages = computed<Message[]>(() => items.value.filter((i) => i.role !== 'tool').map((i) => ({
    id: i.id, call_id: '', role: i.role === 'note' ? 'notice' : i.role, text: i.text, time: i.time, final: true, interrupted: false,
  } as Message)))

  function open(ident: string) {
    if (id.value !== ident) {
      items.value = []
      more.value = false
      query.value = ''
      last.value = agents.items.find((a) => a.id === ident) ?? null
    }
    id.value = ident
    request()
    useUIStore().showSettings(false)
  }
  function request() {
    if (!id.value) return
    loading.value = true
    loadingOlder.value = false
    problem.value = null
    sendToEngine({ type: 'open_session', id: id.value })
  }
  function close() {
    if (!id.value) return
    id.value = null
    items.value = []
    sendToEngine({ type: 'close_session' })
  }
  function older() {
    if (!id.value || !more.value || loadingOlder.value) return
    loadingOlder.value = true
    sendToEngine({ type: 'older_items', id: id.value })
  }
  function send() {
    const ident = id.value
    const text = ident ? (drafts.value[ident] ?? '').trim() : ''
    if (!ident || !text || sending.value[ident]) return
    sending.value[ident] = true
    sendProblem.value[ident] = null
    sendToEngine({ type: 'send_to_session', id: ident, text })
  }

  function onSession(m: EngineMessage) {
    if (m.id !== id.value) return // the user has opened another one meanwhile
    items.value = (m.items as SessionItem[]) ?? []
    more.value = !!m.more
    startedHere.value = !!m.started_here
    canSend.value = m.can_send !== false
    loading.value = false
    loadingOlder.value = false
    problem.value = null
  }
  function onItems(m: EngineMessage) {
    if (m.id !== id.value) return
    const incoming = (m.items as SessionItem[]) ?? []
    const at = new Map(items.value.map((i, n) => [i.id, n]))
    const next = [...items.value]
    const fresh = incoming.filter((i) => {
      const n = at.get(i.id)
      if (n !== undefined) next[n] = i
      return n === undefined
    })
    items.value = m.older ? [...fresh, ...next] : [...next, ...fresh]
    more.value = !!m.more
    if (m.older) loadingOlder.value = false
  }
  function onProblem(m: EngineMessage) {
    if (m.id !== id.value) return
    problem.value = String(m.error ?? 'I could not read that session.')
    loading.value = false
    loadingOlder.value = false
  }
  function onSent(m: EngineMessage) {
    const ident = String(m.id)
    sending.value[ident] = false
    sendProblem.value[ident] = (m.error as string) ?? null
    if (!m.error) drafts.value[ident] = ''
    else if (ident !== id.value) useUIStore().notify(String(m.error), 'error', 6000)
  }
  /** The engine was started again and knows nothing about what is open or on its way. */
  function reconnect() {
    for (const ident of Object.keys(sending.value).filter((k) => sending.value[k])) {
      sending.value[ident] = false
      sendProblem.value[ident] = 'The app restarted while this was sent. Check whether it arrived.'
    }
    request()
  }

  return {
    id, items, more, loading, loadingOlder, problem, startedHere, canSend, query, steps, drafts, sending, sendProblem,
    agent, shownAgent, shown, messages, open, request, close, older, send, onSession, onItems, onProblem, onSent, reconnect,
  }
})
