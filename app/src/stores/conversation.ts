import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Activity, Message } from '@/types'

export type Entry =
  | { kind: 'message'; key: string; message: Message }
  | { kind: 'activity'; key: string; activity: Activity }

/** The live call's transcript, in arrival order. Messages and tool activity share one timeline. */
export const useConversationStore = defineStore('conversation', () => {
  const entries = ref<Entry[]>([])
  const liveCallId = ref<string | null>(null)
  /** Bumped on every change, so the view can follow streaming text cheaply. */
  const revision = ref(0)
  let index = new Map<string, number>()

  function clear() {
    entries.value = []
    index = new Map()
    revision.value++
  }

  function put(entry: Entry) {
    const at = index.get(entry.key)
    if (at === undefined) {
      index.set(entry.key, entries.value.length)
      entries.value.push(entry)
    } else {
      entries.value[at] = entry
    }
    revision.value++
  }

  function upsertMessage(message: Message) {
    if (message.call_id !== liveCallId.value) {
      if (liveCallId.value !== null) clear()
      liveCallId.value = message.call_id
    }
    put({ kind: 'message', key: 'm:' + message.id, message })
  }

  function upsertActivity(activity: Activity) {
    put({ kind: 'activity', key: 'a:' + activity.id, activity })
  }

  const messages = computed(() => entries.value.flatMap((e) => (e.kind === 'message' ? [e.message] : [])))

  function startNewCall() {
    clear()
    liveCallId.value = null
  }

  return { entries, liveCallId, revision, messages, upsertMessage, upsertActivity, clear, startNewCall }
})
