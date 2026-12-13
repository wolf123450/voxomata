import type { Message } from '@/types'

const pad = (n: number) => String(n).padStart(2, '0')

export function formatTime(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function formatDate(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  return d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}

export function formatShort(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  return `${d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}, ${formatTime(iso)}`
}

export function formatDateTime(iso: string): string {
  const t = formatTime(iso)
  return t ? `${formatDate(iso)}, ${t}` : ''
}

/** "just now", "5 min ago", "2 h ago", "3 d ago" */
export function ago(iso: string, now: number = Date.now()): string {
  const t = new Date(iso).getTime()
  if (isNaN(t)) return ''
  const s = Math.max(0, Math.round((now - t) / 1000))
  if (s < 45) return 'just now'
  const m = Math.round(s / 60)
  if (m < 60) return `${m} min ago`
  const h = Math.round(m / 60)
  if (h < 24) return `${h} h ago`
  return `${Math.round(h / 24)} d ago`
}

export function roleName(role: Message['role']): string {
  return role === 'user' ? 'You' : role === 'assistant' ? 'Claude' : role === 'error' ? 'Error' : 'Note'
}

export interface CopyMeta {
  title?: string
  startedAt?: string
}

export function noticeText(m: Message): string {
  return [m.title, m.text.trim()].filter(Boolean).join(': ')
}

/** Readable plain text. */
export function messagesToText(messages: Message[], meta: CopyMeta = {}): string {
  const out: string[] = []
  const head = [meta.title, meta.startedAt ? formatDateTime(meta.startedAt) : ''].filter(Boolean).join(' - ')
  if (head) out.push(head, '')
  for (const m of messages) {
    if (!m.text.trim() && !m.title) continue
    const time = formatTime(m.time)
    if (m.role === 'notice') {
      out.push(`[${noticeText(m)}]`)
    } else {
      const who = m.role === 'error' ? 'Error' : roleName(m.role)
      const flag = m.interrupted ? ' [interrupted]' : ''
      out.push(`${who}${time ? ` (${time})` : ''}${flag}:`, m.text.trim())
    }
    out.push('')
  }
  return out.join('\n').trimEnd() + '\n'
}

/** Markdown. */
export function messagesToMarkdown(messages: Message[], meta: CopyMeta = {}): string {
  const out: string[] = []
  out.push(`# ${meta.title || 'Conversation'}`, '')
  if (meta.startedAt) out.push(`*${formatDateTime(meta.startedAt)}*`, '')
  for (const m of messages) {
    if (!m.text.trim() && !m.title) continue
    const time = formatTime(m.time)
    if (m.role === 'notice') {
      out.push(`> ${noticeText(m).replace(/\n/g, '\n> ')}`, '')
      continue
    }
    const bits = [`**${roleName(m.role)}**`]
    if (time) bits.push(time)
    if (m.interrupted) bits.push('*interrupted*')
    out.push(bits.join(' · '), '', m.text.trim(), '')
  }
  return out.join('\n').trimEnd() + '\n'
}

export function messageToText(m: Message): string {
  return m.text.trim()
}

export function fileSafe(s: string): string {
  return (s || 'conversation').replace(/[\\/:*?"<>|\r\n]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60)
}
