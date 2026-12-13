import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { SettingField, SettingGroup } from '@/types'
import { sendToEngine } from '@/utils/link'

export const SET_DEBOUNCE_MS = 400
const ERROR_WINDOW_MS = 5000

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

/**
 * Settings page data. Nothing here knows any setting key: groups and fields come from the
 * engine's `settings` event. Edits show at once (`draft`), are sent after a short pause, and are
 * dropped again when the engine answers with the real values or an error.
 */
export const useSettingsStore = defineStore('settings', () => {
  const groups = ref<SettingGroup[]>([])
  const received = ref(false)
  const draft = ref<Record<string, unknown>>({})
  const errors = ref<Record<string, string>>({})
  const query = ref('')

  let pending = new Set<string>()
  let inflight = new Set<string>()
  let lastSent: { keys: string[]; at: number } | null = null
  let timer: ReturnType<typeof setTimeout> | undefined

  const fields = computed(() => groups.value.flatMap((g) => g.fields))

  function field(key: string): SettingField | undefined {
    return fields.value.find((f) => f.key === key)
  }

  function valueOf(key: string): unknown {
    if (key in draft.value) return draft.value[key]
    return field(key)?.value
  }

  function isDefault(f: SettingField): boolean {
    return sameValue(valueOf(f.key), f.default)
  }

  function flush() {
    clearTimeout(timer)
    timer = undefined
    if (pending.size === 0) return
    const values: Record<string, unknown> = {}
    for (const k of pending) {
      values[k] = draft.value[k]
      inflight.add(k)
    }
    lastSent = { keys: [...pending], at: Date.now() }
    pending = new Set()
    sendToEngine({ type: 'set', values })
  }

  function set(key: string, value: unknown) {
    draft.value[key] = value
    delete errors.value[key]
    pending.add(key)
    clearTimeout(timer)
    timer = setTimeout(flush, SET_DEBOUNCE_MS)
  }

  function reset(key: string) {
    const f = field(key)
    if (f) set(key, JSON.parse(JSON.stringify(f.default ?? null)))
  }

  /** `settings` event: the engine's values are the truth. */
  function apply(list: SettingGroup[]) {
    groups.value = Array.isArray(list) ? list : []
    received.value = true
    for (const k of inflight) {
      if (!pending.has(k)) delete draft.value[k]
    }
    inflight = new Set()
  }

  /** `error` event. Returns true if it belonged to a recent `set`. */
  function onError(message: string): boolean {
    const keys = new Set<string>(inflight)
    if (lastSent && Date.now() - lastSent.at < ERROR_WINDOW_MS) lastSent.keys.forEach((k) => keys.add(k))
    let attached = false
    for (const k of keys) {
      if (pending.has(k)) continue // the user already changed it again
      errors.value[k] = message
      delete draft.value[k] // revert to the engine's value
      attached = true
    }
    inflight = new Set()
    lastSent = null
    return attached
  }

  function clearError(key: string) {
    delete errors.value[key]
  }

  const visibleGroups = computed(() => {
    const q = query.value.trim().toLowerCase()
    if (!q) return groups.value
    return groups.value
      .map((g) => ({
        ...g,
        fields: g.fields.filter((f) =>
          [f.label, f.help ?? '', f.key, g.label].some((s) => s.toLowerCase().includes(q)),
        ),
      }))
      .filter((g) => g.fields.length > 0)
  })

  return { groups, received, draft, errors, query, fields, visibleGroups, field, valueOf, isDefault, set, reset, flush, apply, onError, clearError }
})
