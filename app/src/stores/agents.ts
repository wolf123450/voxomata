import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Agent, AgentStatus, AppEvent } from '@/types'
import { sendToEngine } from '@/utils/link'

export const AGENT_ORDER: AgentStatus[] = ['blocked', 'busy', 'done', 'failed', 'idle', 'unknown']

export const useAgentsStore = defineStore('agents', () => {
  const items = ref<Agent[]>([])
  const updatedAt = ref<string | null>(null)
  const error = ref<string | null>(null)
  const received = ref(false)

  function set(list: Agent[], updated: string | null, err: string | null) {
    items.value = Array.isArray(list) ? list : []
    updatedAt.value = updated
    error.value = err ?? null
    received.value = true
  }

  const groups = computed(() =>
    AGENT_ORDER.map((status) => ({
      status,
      agents: items.value
        .filter((a) => (AGENT_ORDER.includes(a.status) ? a.status : 'unknown') === status)
        .sort((a, b) => (a.started_at < b.started_at ? 1 : -1)),
    })).filter((g) => g.agents.length > 0),
  )

  const blockedCount = computed(() => items.value.filter((a) => a.status === 'blocked').length)

  // What the app did or noticed, newest first.
  const events = ref<AppEvent[]>([])
  function setEvents(list: AppEvent[]) {
    events.value = [...list].reverse()
  }
  function addEvent(e: AppEvent) {
    events.value = [e, ...events.value.filter((x) => x.id !== e.id)].slice(0, 40)
  }

  function refresh() {
    sendToEngine({ type: 'refresh_agents' })
  }

  return { items, updatedAt, error, received, groups, blockedCount, events, set, setEvents, addEvent, refresh }
})
