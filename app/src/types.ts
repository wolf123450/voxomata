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
}

export type EventKind = 'sent' | 'reply' | 'blocked' | 'finished' | 'failed'
export interface AppEvent {
  id: string
  kind: EventKind
  title: string
  text: string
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

export type ProposalState = 'pending' | 'starting' | 'started' | 'rejected' | 'replaced' | 'failed'
export interface Proposal {
  id: string
  kind?: 'agent' | 'message'
  target?: string | null
  project: string
  folder: string
  task: string
  can_edit: boolean
  allowed_tools: string[]
  state: ProposalState
  error: string | null
  agent_id: string | null
  created_at: string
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

export interface ProjectRule {
  folder: string
  allowed_tools: string[]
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
  type: 'bool' | 'number' | 'text' | 'choice' | 'list' | 'project_rules' | string
  min?: number
  max?: number
  step?: number
  unit?: string
  multiline?: boolean
  folders?: boolean
  options?: { value: string | null; label: string }[]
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
