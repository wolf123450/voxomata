import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { UpdateStatus } from '@/types'
import type { Updater } from '@/transport/updater'
import { load, save } from '@/utils/storage'
import { useEngineStore } from './engine'
import { useUIStore } from './ui'

export const FIRST_CHECK_MS = 10_000
export const CHECK_EVERY_MS = 6 * 60 * 60_000

/** New versions of this app. Not the news of the sessions, which is in updates.ts. */
export const useAppUpdateStore = defineStore('appUpdate', () => {
  const ui = useUIStore()
  const engine = useEngineStore()

  const status = ref<UpdateStatus | null>(null)
  const auto = ref<boolean>(load('auto_update', true))
  /** The version and phase of the last notice that was closed. */
  const dismissed = ref<string>(load('update_dismissed', ''))
  /** The user pressed Update, so show how it goes. */
  const asked = ref(false)
  let updater: Updater | null = null

  const phase = computed(() => status.value?.phase ?? 'idle')
  const version = computed(() => status.value?.release?.version ?? '')
  const working = computed(() => ['downloading', 'preparing', 'installing'].includes(phase.value))
  const percent = computed(() => Math.round((status.value?.progress ?? 0) * 100))
  const progressText = computed(() => {
    switch (phase.value) {
      case 'downloading': return `Downloading ${version.value}: ${percent.value}%`
      case 'preparing': return `${status.value?.step || 'Preparing'}. This can take a few minutes.`
      case 'installing': return 'Installing and restarting'
      default: return ''
    }
  })

  const noticeKey = computed(() => `${version.value} ${phase.value}`)
  const notice = computed<'available' | 'working' | 'ready' | null>(() => {
    if (working.value) return asked.value || phase.value === 'installing' ? 'working' : null
    if (dismissed.value === noticeKey.value) return null
    if (phase.value === 'ready') return 'ready'
    // With automatic updates it is on its way already, or it failed and is tried again later. Settings shows why.
    if (phase.value === 'available' && (!auto.value || !status.value?.can_install || asked.value)) return 'available'
    return null
  })
  function dismiss() {
    dismissed.value = noticeKey.value
    save('update_dismissed', noticeKey.value)
  }

  async function run(what: 'check' | 'prepare' | 'cancel' | 'install') {
    try {
      await updater?.[what]()
    } catch (e) {
      ui.notify(String(e), 'error', 10_000)
    }
  }

  async function check() {
    await run('check')
    if (auto.value) await prepareIfFound()
  }
  async function prepareIfFound() {
    if (phase.value === 'available' && status.value?.can_install) await run('prepare')
  }
  async function update() {
    asked.value = true
    await run('prepare')
    if (!status.value?.error) asked.value = false
  }
  async function cancel() {
    asked.value = false
    await run('cancel')
  }
  async function install() {
    if (!engine.inCall) await run('install')
  }

  function setAuto(on: boolean) {
    auto.value = on
    save('auto_update', on)
    if (on) prepareIfFound()
  }

  async function init(u: Updater) {
    updater = u
    await u.connect((s) => (status.value = s))
    const now = status.value!.version
    const last = load('last_version', now)
    save('last_version', now)
    if (last !== now) ui.notify(`Voxomata is now version ${now}.`, 'success', 8000)
    setTimeout(check, FIRST_CHECK_MS) // the engine loads its models first
    setInterval(check, CHECK_EVERY_MS)
  }

  return { status, phase, version, auto, working, percent, progressText, notice, dismiss, check, update, cancel, install, setAuto, init }
})
