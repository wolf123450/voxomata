import type { EngineMessage } from '@/types'

/** The stores talk to the engine through this, so tests can swap it. */
type Sender = (msg: EngineMessage) => void
let sender: Sender | null = null

export function setSender(fn: Sender | null) {
  sender = fn
}

export function sendToEngine(msg: EngineMessage) {
  sender?.(msg)
}
