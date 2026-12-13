import type { EngineMessage, ExitInfo } from '@/types'

export interface TransportHandlers {
  onMessage(msg: EngineMessage): void
  onExit(info: ExitInfo): void
}

export interface Transport {
  /** Begin listening. Resolves when it is safe to send `hello`. */
  connect(handlers: TransportHandlers): Promise<{ running: boolean; exit?: ExitInfo | null; fake?: boolean }>
  send(msg: EngineMessage): Promise<void>
  restart(): Promise<void>
  /** Asks for attention without taking the focus. */
  alert?(): Promise<void>
  /** Short name shown in the UI footer, e.g. "mock". */
  readonly kind: 'tauri' | 'mock'
}
