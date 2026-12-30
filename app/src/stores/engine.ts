import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Agent, AppEvent, CallDetail, CallSummary, EngineMessage, EngineState, ExitInfo, FeedbackList, Message, Note, SettingGroup, Activity } from '@/types'
import type { Transport } from '@/transport/types'
import { sendToEngine, setSender } from '@/utils/link'
import { useConversationStore } from './conversation'
import { useAgentsStore } from './agents'
import { useUpdatesStore } from './updates'
import { useCallsStore } from './calls'
import { useSessionStore } from './session'
import { useMemoryStore } from './memory'
import { useSettingsStore } from './settings'
import { useUIStore } from './ui'

const STATES: EngineState[] = ['loading', 'off', 'listening', 'hearing', 'thinking', 'speaking']

/** Connection to the engine and its status. Routes each incoming message to the right store. */
export const useEngineStore = defineStore('engine', () => {
  const state = ref<EngineState>('loading')
  const detail = ref('')
  const level = ref(0)
  const connected = ref(false) // the transport is up
  const greeted = ref(false) // the engine has answered at least once
  const crash = ref<ExitInfo | null>(null)
  const fatal = ref<string | null>(null)
  const fake = ref(false)
  const kind = ref<'tauri' | 'mock'>('mock')
  let transport: Transport | null = null

  const inCall = computed(() => !['loading', 'off'].includes(state.value))
  const dead = computed(() => crash.value !== null || fatal.value !== null)

  async function init(t: Transport) {
    transport = t
    kind.value = t.kind
    setSender((msg) => {
      t.send(msg).catch((e) => useUIStore().notify(`Could not reach the engine: ${e}`, 'error', 5000))
    })
    const status = await t.connect({
      onMessage: handle,
      onExit: (info) => {
        crash.value = info
        state.value = 'off'
        level.value = 0
      },
    })
    connected.value = true
    fake.value = !!status.fake
    if (!status.running && status.exit) crash.value = status.exit
    else if (!status.running) crash.value = { code: null, stderr: [] }
    if (!crash.value) sendToEngine({ type: 'hello' })
  }

  async function restart() {
    if (!transport) return
    crash.value = null
    fatal.value = null
    greeted.value = false
    state.value = 'loading'
    detail.value = ''
    level.value = 0
    try {
      await transport.restart()
      sendToEngine({ type: 'hello' })
      useSessionStore().reconnect()
    } catch (e) {
      crash.value = { code: null, stderr: [String(e)] }
    }
  }

  function handle(msg: EngineMessage) {
    greeted.value = true
    switch (msg.type) {
      case 'status': {
        const s = msg.state as EngineState
        if (STATES.includes(s)) state.value = s
        detail.value = typeof msg.detail === 'string' ? msg.detail : ''
        if (s === 'off' || s === 'loading') level.value = 0
        break
      }
      case 'level':
        level.value = Math.max(0, Math.min(1, Number(msg.mic) || 0))
        break
      case 'message':
        if (msg.message) useConversationStore().upsertMessage(msg.message as Message)
        break
      case 'activity':
        useConversationStore().upsertActivity({ id: String(msg.id), label: String(msg.label ?? ''), state: msg.state as Activity['state'] })
        break
      case 'agents':
        useAgentsStore().set((msg.items as Agent[]) ?? [], (msg.updated_at as string) ?? null, (msg.error as string) ?? null)
        break
      case 'events':
        useUpdatesStore().set((msg.items as AppEvent[]) ?? [])
        break
      case 'event': {
        const e = msg.event as AppEvent | undefined
        if (!e) break
        useUpdatesStore().add(e)
        if (e.kind !== 'sent' && e.kind !== 'memory') transport?.alert?.().catch(() => {})
        if (!inCall.value) useUIStore().notify(e.title, e.kind === 'failed' ? 'error' : e.kind === 'blocked' ? 'warning' : 'info', 8000)
        break
      }
      case 'memory':
        useMemoryStore().set((msg.notes as Note[]) ?? [], (msg.feedback as FeedbackList[]) ?? [], (msg.error as string) ?? null)
        break
      case 'settings':
        useSettingsStore().apply((msg.groups as SettingGroup[]) ?? [])
        break
      case 'calls':
        useCallsStore().setItems((msg.items as CallSummary[]) ?? [])
        break
      case 'call':
        useCallsStore().onCall({ id: String(msg.id), started_at: String(msg.started_at ?? ''), messages: (msg.messages as Message[]) ?? [] } as CallDetail)
        break
      case 'session':
        useSessionStore().onSession(msg)
        break
      case 'session_items':
        useSessionStore().onItems(msg)
        break
      case 'session_problem':
        useSessionStore().onProblem(msg)
        break
      case 'session_sent':
        useSessionStore().onSent(msg)
        break
      case 'error': {
        const text = String(msg.message ?? 'Unknown error')
        useSettingsStore().onError(text)
        if (msg.fatal) fatal.value = text
        else useUIStore().notify(text, 'error', 6000)
        break
      }
      default:
        break // unknown types are ignored
    }
  }

  // Commands
  function startCall() {
    if (inCall.value || state.value === 'loading') return
    useConversationStore().startNewCall()
    useCallsStore().backToLive()
    sendToEngine({ type: 'start_call' })
  }
  function endCall() {
    if (inCall.value) sendToEngine({ type: 'end_call' })
  }
  function toggleCall() {
    if (inCall.value) endCall()
    else startCall()
  }
  function sendText(text: string): boolean {
    const t = text.trim()
    if (!t || !inCall.value) return false
    sendToEngine({ type: 'send_text', text: t })
    return true
  }
  function stopSpeaking() {
    if (state.value === 'speaking') sendToEngine({ type: 'stop_speaking' })
  }
  function previewVoice() {
    sendToEngine({ type: 'preview_voice' })
  }

  return { state, detail, level, connected, greeted, crash, fatal, fake, kind, inCall, dead, init, restart, handle, startCall, endCall, toggleCall, sendText, stopSpeaking, previewVoice }
})
