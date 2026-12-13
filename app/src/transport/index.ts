import type { Transport } from './types'
import { TauriTransport } from './tauri'
import { MockTransport } from './mock'

export const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

export function createTransport(): Transport {
  return isTauri ? new TauriTransport() : new MockTransport()
}
