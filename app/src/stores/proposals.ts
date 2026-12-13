import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Proposal } from '@/types'
import { sendToEngine } from '@/utils/link'

/** Proposals by id. The card shows the newest one that still needs attention. */
export const useProposalsStore = defineStore('proposals', () => {
  const byId = ref<Record<string, Proposal>>({})
  /** What the user clicked, until the engine answers with a new state. */
  const answering = ref<Record<string, 'approve' | 'reject'>>({})
  const dismissed = ref<Record<string, boolean>>({})

  function upsert(p: Proposal) {
    const old = byId.value[p.id]
    byId.value[p.id] = p
    if (!old || old.state !== p.state) delete answering.value[p.id]
  }

  const current = computed<Proposal | null>(() => {
    const visible = Object.values(byId.value).filter((p) => {
      if (dismissed.value[p.id]) return false
      return p.state === 'pending' || p.state === 'starting' || p.state === 'started' || p.state === 'failed'
    })
    visible.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    // A pending or starting one outranks one that only reports an outcome.
    return visible.find((p) => p.state === 'pending' || p.state === 'starting') ?? visible[0] ?? null
  })

  function approve(id: string) {
    const p = byId.value[id]
    if (!p || p.state !== 'pending' || answering.value[id]) return
    answering.value[id] = 'approve'
    sendToEngine({ type: 'approve', id })
  }

  function reject(id: string) {
    const p = byId.value[id]
    if (!p || p.state !== 'pending' || answering.value[id]) return
    answering.value[id] = 'reject'
    sendToEngine({ type: 'reject', id })
  }

  function dismiss(id: string) {
    dismissed.value[id] = true
  }

  return { byId, answering, current, upsert, approve, reject, dismiss }
})
