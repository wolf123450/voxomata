import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Agent, AgentStatus } from '@/types'
import { sendToEngine } from '@/utils/link'

export type AgentGroup = 'blocked' | 'busy' | 'stopped' | 'idle'
const ORDER: AgentGroup[] = ['blocked', 'busy', 'stopped', 'idle']
const GROUP: Partial<Record<AgentStatus, AgentGroup>> = { blocked: 'blocked', busy: 'busy', done: 'stopped', failed: 'stopped' }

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

  const query = ref('')
  const groups = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    const found = items.value.filter((a) => words.every((w) => `${a.name} ${a.project}`.toLowerCase().includes(w)))
    return ORDER.map((group) => ({
      group,
      agents: found.filter((a) => (GROUP[a.status] ?? 'idle') === group).sort((a, b) => (a.started_at < b.started_at ? 1 : -1)),
    })).filter((g) => g.agents.length > 0)
  })

  const blockedCount = computed(() => items.value.filter((a) => a.status === 'blocked').length)

  function refresh() {
    sendToEngine({ type: 'refresh_agents' })
  }

  return { items, updatedAt, error, received, query, groups, blockedCount, set, refresh }
})
