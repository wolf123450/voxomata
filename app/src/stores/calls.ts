import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { CallDetail, CallSummary } from '@/types'
import { sendToEngine } from '@/utils/link'
import { useConversationStore } from './conversation'
import { useSessionStore } from './session'

/** Past calls. Opening one never touches the live transcript. */
export const useCallsStore = defineStore('calls', () => {
  const items = ref<CallSummary[]>([])
  const query = ref('')
  const viewingId = ref<string | null>(null)
  const viewing = ref<CallDetail | null>(null)
  const loading = ref(false)

  const filtered = computed(() => {
    const q = query.value.trim().toLowerCase()
    return q ? items.value.filter((c) => (c.title || '').toLowerCase().includes(q)) : items.value
  })

  const viewingSummary = computed(() => items.value.find((c) => c.id === viewingId.value) ?? null)
  const isViewingOld = computed(() => viewingId.value !== null)

  function setItems(list: CallSummary[]) {
    items.value = Array.isArray(list) ? list : []
    if (viewingId.value && !items.value.some((c) => c.id === viewingId.value)) backToLive()
  }

  function open(id: string) {
    useSessionStore().close()
    if (id === useConversationStore().liveCallId) {
      backToLive()
      return
    }
    viewingId.value = id
    viewing.value = null
    loading.value = true
    sendToEngine({ type: 'get_call', id })
  }

  function onCall(detail: CallDetail) {
    if (detail.id !== viewingId.value) return // an answer nobody is waiting for
    viewing.value = detail
    loading.value = false
  }

  function backToLive() {
    viewingId.value = null
    viewing.value = null
    loading.value = false
  }

  function remove(id: string) {
    sendToEngine({ type: 'delete_call', id })
    items.value = items.value.filter((c) => c.id !== id)
    if (viewingId.value === id) backToLive()
  }

  return { items, query, viewingId, viewing, loading, filtered, viewingSummary, isViewingOld, setItems, open, onCall, backToLive, remove }
})
