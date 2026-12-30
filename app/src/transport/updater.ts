import { isTauri } from '.'
import type { UpdateStatus } from '@/types'

/** The part of the app that updates it (src-tauri/src/update.rs). It works without the engine. */
export interface Updater {
  /** Calls `onStatus` with the status now and after every change. */
  connect(onStatus: (s: UpdateStatus) => void): Promise<void>
  check(): Promise<void>
  prepare(): Promise<void>
  cancel(): Promise<void>
  /** Restarts the app if it works, and throws if it does not. */
  install(): Promise<void>
}

const tauriUpdater: Updater = {
  async connect(onStatus) {
    const { listen } = await import('@tauri-apps/api/event')
    await listen<UpdateStatus>('update-status', (e) => onStatus(e.payload))
    onStatus(await call<UpdateStatus>('update_status'))
  },
  check: () => call('update_check'),
  prepare: () => call('update_prepare'),
  cancel: () => call('update_cancel'),
  install: () => call('update_install'),
}

async function call<T>(command: string): Promise<T> {
  const { invoke } = await import('@tauri-apps/api/core')
  return invoke<T>(command)
}

/** For a plain browser. URL options: ?update=available | source | fails | none (default). */
function mockUpdater(): Updater {
  const scene = new URLSearchParams(location.search).get('update') ?? 'none'
  let emit: (s: UpdateStatus) => void = () => {}
  let status: UpdateStatus = { version: '0.1.0', can_install: scene !== 'source', phase: 'idle', release: null, progress: 0, step: '', error: null, checked: null }
  let stopped = false
  const change = (s: Partial<UpdateStatus>) => emit((status = { ...status, ...s }))
  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
  return {
    async connect(onStatus) {
      emit = onStatus
      emit(status)
    },
    async check() {
      const { phase } = status
      change({ phase: 'checking', error: null })
      await wait(500)
      if (phase === 'ready' || scene === 'none') return change({ phase, checked: Date.now() })
      change({
        phase: 'available', checked: Date.now(),
        release: { version: '0.2.0', date: new Date(Date.now() - 7_200_000).toISOString(), page: 'https://github.com/wolf123450/voxomata/releases/tag/v0.2.0', notes: '- Read along with a session in the window, and write to it\n- Update from the releases on GitHub' },
      })
    },
    async prepare() {
      stopped = false
      change({ phase: 'downloading', progress: 0, error: null })
      for (let p = 0; p <= 1 && !stopped; p += 0.1) {
        await wait(150)
        change({ progress: p })
      }
      if (!stopped) change({ phase: 'preparing', step: 'Getting the Python packages' })
      for (let i = 0; i < 10 && !stopped; i++) await wait(150)
      if (stopped) change({ phase: 'available', step: '' })
      else if (scene === 'fails') change({ phase: 'available', step: '', error: 'Getting the Python packages failed. error: Failed to fetch: connection timed out' })
      else change({ phase: 'ready', step: '' })
    },
    async cancel() {
      stopped = true
    },
    async install() {
      change({ phase: 'installing' })
      await wait(500)
      change({ version: '0.2.0', phase: 'idle', release: null })
    },
  }
}

export function createUpdater(): Updater {
  return isTauri ? tauriUpdater : mockUpdater()
}
