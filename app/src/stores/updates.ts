import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import type { AppEvent, EventKind } from '@/types'
import { sendToEngine } from '@/utils/link'
import { load, save } from '@/utils/storage'

export const KINDS: { value: EventKind | 'all'; label: string }[] = [
  { value: 'all', label: 'Everything' },
  { value: 'blocked', label: 'Needs you' },
  { value: 'reply', label: 'Replies' },
  { value: 'finished', label: 'Finished' },
  { value: 'failed', label: 'Problems' },
  { value: 'sent', label: 'Done for you' },
  { value: 'memory', label: 'Memory' },
]

/** What the app did or noticed. The engine keeps the list until the user clears it. */
export const useUpdatesStore = defineStore('updates', () => {
  const items = ref<AppEvent[]>([]) // newest first
  const received = ref(false)
  const query = ref('')
  const saved = load<string>('updates_kind', 'all')
  const kind = ref<EventKind | 'all'>(KINDS.find((k) => k.value === saved)?.value ?? 'all')
  const oldestFirst = ref<boolean>(load('updates_oldest_first', false))
  const seen = ref<string>(load('updates_seen', '')) // id of the newest update the user has had on screen
  watch(kind, (v) => save('updates_kind', v))
  watch(oldestFirst, (v) => save('updates_oldest_first', v))

  function set(list: AppEvent[]) {
    items.value = [...list].reverse()
    received.value = true
  }
  function add(e: AppEvent) {
    items.value = [e, ...items.value.filter((x) => x.id !== e.id)]
  }

  const shown = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    const out = items.value.filter((e) => {
      const text = `${e.title} ${e.text}`.toLowerCase()
      return (kind.value === 'all' || e.kind === kind.value) && words.every((w) => text.includes(w))
    })
    return oldestFirst.value ? out.reverse() : out
  })
  const filtered = computed(() => shown.value.length !== items.value.length)

  const unseen = computed(() => {
    const at = items.value.findIndex((e) => e.id === seen.value)
    return at === -1 ? items.value.length : at
  })
  function markSeen() {
    seen.value = items.value[0]?.id ?? ''
    save('updates_seen', seen.value)
  }

  function showAll() {
    query.value = ''
    kind.value = 'all'
  }
  function clear(ids: string[]) {
    const gone = new Set(ids)
    if (gone.has(seen.value)) {
      // Keep counting from the same place: the next older update that stays.
      const at = items.value.findIndex((e) => e.id === seen.value)
      seen.value = items.value.slice(at).find((e) => !gone.has(e.id))?.id ?? ''
      save('updates_seen', seen.value)
    }
    items.value = items.value.filter((e) => !gone.has(e.id))
    sendToEngine({ type: 'clear_updates', ids })
  }

  return { items, received, query, kind, oldestFirst, shown, filtered, unseen, set, add, markSeen, showAll, clear }
})
