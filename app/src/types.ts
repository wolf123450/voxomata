// Protocol types. Source of truth: docs/CONTRACT.md

export type EngineState = 'loading' | 'off' | 'listening' | 'hearing' | 'thinking' | 'speaking'
export type Role = 'user' | 'assistant' | 'notice' | 'error'

export interface Message {
  id: string
  call_id: string
  role: Role
  text: string
  time: string
  final: boolean
  interrupted: boolean
  /** Only for notices about something the app did or noticed. */
  kind?: EventKind
  title?: string
  agent_id?: string | null
}

export type EventKind = 'sent' | 'reply' | 'blocked' | 'finished' | 'failed' | 'memory'
export interface AppEvent {
  id: string
  kind: EventKind
  title: string
  text: string
  time: string
  /** The session it is about, if any. */
  agent_id?: string | null
}

export interface Note {
  id: string
  text: string
  time: string
}
/** Comments that were collected in a call and not sent to a session yet. */
export interface FeedbackList {
  about: string
  comments: string[]
  time: string
}

export interface Activity {
  id: string
  label: string
  state: 'running' | 'done' | 'failed'
}

export type AgentStatus = 'busy' | 'idle' | 'blocked' | 'done' | 'failed' | 'unknown'
export interface Agent {
  id: string
  name: string
  project: string
  folder: string
  kind: 'interactive' | 'background'
  status: AgentStatus
  started_at: string
}

/** Something a session said or did. The same id again replaces the earlier one. */
export interface SessionItem {
  id: string
  role: 'user' | 'assistant' | 'tool' | 'note' | 'error'
  text: string
  time: string
  /** The rest is for tools. */
  state?: 'running' | 'done' | 'failed' | 'stopped'
  name?: string
  about?: string
  input?: string
  output?: string
  questions?: { question: string; options: string[] }[]
  plan?: string
}

export interface CallSummary {
  id: string
  started_at: string
  title: string
  message_count: number
}

export interface CallDetail {
  id: string
  started_at: string
  messages: Message[]
}

export interface FieldBase {
  key: string
  label: string
  help?: string
  applies?: 'now' | 'next_call'
  default: unknown
  value: unknown
}
export type SettingValue = unknown
export type SettingField = FieldBase & {
  type: 'bool' | 'number' | 'text' | 'choice' | 'list' | string
  min?: number
  max?: number
  step?: number
  unit?: string
  multiline?: boolean
  folders?: boolean
  options?: { value: string | null; label: string }[]
  /** A choice that also takes a value that is not in the list. */
  custom?: boolean
}
export interface SettingGroup {
  id: string
  label: string
  fields: SettingField[]
}

// Anything coming from the engine: always has `type`; unknown ones are ignored.
export type EngineMessage = { type: string; [k: string]: unknown }

export interface ExitInfo {
  code: number | null
  stderr: string[]
  log_path?: string
}

/** What src-tauri/src/update.rs says about updates of this app. */
export interface UpdateStatus {
  version: string
  /** False when this copy was built from source. */
  can_install: boolean
  phase: 'idle' | 'checking' | 'available' | 'downloading' | 'preparing' | 'ready' | 'installing'
  release: { version: string; notes: string; page: string; date: string } | null
  /** Of the download, from 0 to 1. */
  progress: number
  step: string
  error: string | null
  checked: number | null
}
