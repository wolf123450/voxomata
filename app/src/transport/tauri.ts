import type { EngineMessage, ExitInfo } from '@/types'
import type { Transport, TransportHandlers } from './types'

export class TauriTransport implements Transport {
  readonly kind = 'tauri' as const

  async connect(h: TransportHandlers) {
    const { invoke } = await import('@tauri-apps/api/core')
    const { listen } = await import('@tauri-apps/api/event')
    await listen<string>('engine-line', (e) => {
      try {
        const obj = JSON.parse(e.payload)
        if (obj && typeof obj === 'object' && typeof obj.type === 'string') h.onMessage(obj)
      } catch {
        console.warn('[engine] not JSON:', e.payload)
      }
    })
    await listen<ExitInfo>('engine-exit', (e) => h.onExit(e.payload))
    const st = await invoke<{ running: boolean; exit: ExitInfo | null; fake: boolean }>('engine_ready')
    return st
  }

  async send(msg: EngineMessage) {
    const { invoke } = await import('@tauri-apps/api/core')
    await invoke('engine_send', { line: JSON.stringify(msg) })
  }

  /** Flashes the taskbar button, or bounces the Dock icon once. Does nothing if the window already has the focus. */
  async alert() {
    const { getCurrentWindow, UserAttentionType } = await import('@tauri-apps/api/window')
    await getCurrentWindow().requestUserAttention(UserAttentionType.Informational)
  }

  async restart() {
    const { invoke } = await import('@tauri-apps/api/core')
    await invoke('engine_restart')
  }
}
