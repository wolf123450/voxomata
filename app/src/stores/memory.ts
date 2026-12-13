import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import type { FeedbackList, Note } from '@/types'
import { sendToEngine } from '@/utils/link'
import { load, save } from '@/utils/storage'

export const SORTS = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'text', label: 'A to Z' },
] as const
export type Sort = (typeof SORTS)[number]['value']

/** The same spacing as the engine saves. */
export const tidy = (text: string) => text.trim().split(/\s+/).join(' ')

/** What Claude keeps between calls. The engine has the real list and sends it after every change. */
export const useMemoryStore = defineStore('memory', () => {
  const notes = ref<Note[]>([]) // oldest first
  const feedback = ref<FeedbackList[]>([])
  const problem = ref<string | null>(null)
  const received = ref(false)
  const query = ref('')
  const saved = load<string>('memory_sort', 'newest')
  const sort = ref<Sort>(SORTS.find((s) => s.value === saved)?.value ?? 'newest')
  watch(sort, (v) => save('memory_sort', v))

  function set(list: Note[], lists: FeedbackList[], error: string | null) {
    notes.value = list
    feedback.value = lists
    problem.value = error
    received.value = true
  }

  const shown = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    const out = notes.value.filter((n) => words.every((w) => n.text.toLowerCase().includes(w)))
    if (sort.value === 'text') return out.sort((a, b) => a.text.localeCompare(b.text))
    const order = new Map(notes.value.map((n, i) => [n.id, i]))
    const sign = sort.value === 'oldest' ? 1 : -1
    return out.sort((a, b) => sign * (Date.parse(a.time) - Date.parse(b.time) || order.get(a.id)! - order.get(b.id)!))
  })
  const filtered = computed(() => shown.value.length !== notes.value.length)

  /** True once the engine has this text. A refused note never arrives, so the user's text can stay in its box. */
  function has(text: string): boolean {
    const t = tidy(text).toLowerCase()
    return notes.value.some((n) => n.text.toLowerCase() === t)
  }

  function saveNote(text: string, id?: string) {
    sendToEngine({ type: 'save_note', text: tidy(text), ...(id ? { id } : {}) })
  }
  function remove(ids: string[]) {
    sendToEngine({ type: 'delete_notes', ids })
  }
  function dropFeedback(about: string) {
    sendToEngine({ type: 'drop_feedback', about })
  }

  return { notes, feedback, problem, received, query, sort, shown, filtered, set, has, saveNote, remove, dropFeedback }
})
