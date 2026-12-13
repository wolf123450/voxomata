import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { AppEvent, EngineMessage, Message, SettingGroup } from '@/types'
import { setSender } from '@/utils/link'
import { useEngineStore } from '@/stores/engine'
import { useConversationStore } from '@/stores/conversation'
import { useSettingsStore, SET_DEBOUNCE_MS } from '@/stores/settings'
import { useCallsStore } from '@/stores/calls'
import { useAgentsStore } from '@/stores/agents'
import { useUpdatesStore } from '@/stores/updates'
import { useMemoryStore } from '@/stores/memory'
import { mount } from '@vue/test-utils'
import MemoryEditor from '@/components/settings/MemoryEditor.vue'
import AppIcon from '@/components/AppIcon.vue'
import { messagesToMarkdown, messagesToText } from '@/utils/format'

let sent: EngineMessage[]

beforeEach(() => {
  setActivePinia(createPinia())
  sent = []
  setSender((m) => sent.push(m))
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

const msg = (id: string, text: string, extra: Partial<Message> = {}): Message => ({
  id, call_id: 'c1', role: 'assistant', text, time: new Date(2026, 0, 5, 10, 32).toISOString(), final: false, interrupted: false, ...extra,
})

describe('streaming messages', () => {
  it('replaces a message with the same id and keeps its place', () => {
    const engine = useEngineStore()
    const conv = useConversationStore()
    engine.handle({ type: 'message', message: msg('1', 'Hel') })
    engine.handle({ type: 'message', message: msg('2', 'next', { role: 'user', final: true }) })
    engine.handle({ type: 'message', message: msg('1', 'Hello there', { final: true }) })
    expect(conv.messages.map((m) => m.id)).toEqual(['1', '2'])
    expect(conv.messages[0].text).toBe('Hello there')
    expect(conv.messages[0].final).toBe(true)
  })

  it('puts tool activity in the timeline and updates it in place', () => {
    const engine = useEngineStore()
    const conv = useConversationStore()
    engine.handle({ type: 'message', message: msg('1', 'a', { final: true }) })
    engine.handle({ type: 'activity', id: 'x', label: 'Checking', state: 'running' })
    engine.handle({ type: 'activity', id: 'x', label: 'Checking', state: 'done' })
    expect(conv.entries.map((e) => e.kind)).toEqual(['message', 'activity'])
    const a = conv.entries[1]
    expect(a.kind === 'activity' && a.activity.state).toBe('done')
  })

  it('starts a fresh transcript when a message from a new call arrives', () => {
    const engine = useEngineStore()
    const conv = useConversationStore()
    engine.handle({ type: 'message', message: msg('1', 'old') })
    engine.handle({ type: 'message', message: msg('9', 'new', { call_id: 'c2' }) })
    expect(conv.messages.map((m) => m.id)).toEqual(['9'])
  })

  it('ignores unknown message types', () => {
    const engine = useEngineStore()
    expect(() => engine.handle({ type: 'from_the_future', x: 1 })).not.toThrow()
  })
})

const groups = (): SettingGroup[] => [
  {
    id: 'g', label: 'G', fields: [
      { key: 'speed', label: 'Speed', type: 'number', min: 0, max: 2, step: 0.1, default: 1, value: 1, applies: 'now' },
      { key: 'on', label: 'On', type: 'bool', default: true, value: true, applies: 'now' },
    ],
  },
]

describe('settings round trip', () => {
  it('shows an edit at once, sends it after the debounce, and merges several edits', () => {
    const engine = useEngineStore()
    const s = useSettingsStore()
    engine.handle({ type: 'settings', groups: groups() })
    s.set('speed', 1.5)
    s.set('speed', 1.6)
    s.set('on', false)
    expect(s.valueOf('speed')).toBe(1.6)
    expect(sent).toEqual([])
    vi.advanceTimersByTime(SET_DEBOUNCE_MS + 1)
    expect(sent).toEqual([{ type: 'set', values: { speed: 1.6, on: false } }])
    // The engine confirms with the saved values.
    const saved = groups()
    saved[0].fields[0].value = 1.6
    saved[0].fields[1].value = false
    engine.handle({ type: 'settings', groups: saved })
    expect(s.valueOf('speed')).toBe(1.6)
    expect(Object.keys(s.draft)).toEqual([])
  })

  it('reverts to the engine value and keeps the message when the engine refuses', () => {
    const engine = useEngineStore()
    const s = useSettingsStore()
    engine.handle({ type: 'settings', groups: groups() })
    s.set('speed', 5)
    vi.advanceTimersByTime(SET_DEBOUNCE_MS + 1)
    engine.handle({ type: 'error', message: 'Speed must be between 0 and 2', fatal: false })
    expect(s.valueOf('speed')).toBe(1)
    expect(s.errors.speed).toBe('Speed must be between 0 and 2')
    engine.handle({ type: 'settings', groups: groups() }) // the unchanged settings
    expect(s.valueOf('speed')).toBe(1)
    expect(s.errors.speed).toBeDefined()
    s.set('speed', 1.2) // a new edit clears the message
    expect(s.errors.speed).toBeUndefined()
  })

  it('reset sends the default, and isDefault follows the value', () => {
    const engine = useEngineStore()
    const s = useSettingsStore()
    const g = groups()
    g[0].fields[0].value = 1.7
    engine.handle({ type: 'settings', groups: g })
    expect(s.isDefault(s.field('speed')!)).toBe(false)
    s.reset('speed')
    vi.advanceTimersByTime(SET_DEBOUNCE_MS + 1)
    expect(sent).toEqual([{ type: 'set', values: { speed: 1 } }])
  })

  it('searches by label, help or group without knowing any key', () => {
    const engine = useEngineStore()
    const s = useSettingsStore()
    engine.handle({ type: 'settings', groups: groups() })
    s.query = 'spee'
    expect(s.visibleGroups[0].fields.map((f) => f.key)).toEqual(['speed'])
    s.query = 'nothing like it'
    expect(s.visibleGroups).toEqual([])
  })
})

describe('old call versus live call', () => {
  it('opening a past call leaves the live transcript untouched', () => {
    const engine = useEngineStore()
    const conv = useConversationStore()
    const calls = useCallsStore()
    engine.handle({ type: 'message', message: msg('1', 'live text', { call_id: 'live' }) })
    engine.handle({ type: 'calls', items: [{ id: 'old', started_at: '2026-01-01T10:00:00+00:00', title: 'Old', message_count: 1 }] })
    calls.open('old')
    expect(sent[sent.length - 1]).toEqual({ type: 'get_call', id: 'old' })
    expect(calls.loading).toBe(true)
    engine.handle({ type: 'call', id: 'old', started_at: '2026-01-01T10:00:00+00:00', messages: [msg('o1', 'old text', { call_id: 'old', final: true })] })
    expect(calls.viewing?.messages[0].text).toBe('old text')
    // live messages keep arriving and stay separate
    engine.handle({ type: 'message', message: msg('2', 'more live', { call_id: 'live' }) })
    expect(conv.messages.map((m) => m.text)).toEqual(['live text', 'more live'])
    expect(calls.viewing?.messages).toHaveLength(1)
    calls.backToLive()
    expect(calls.isViewingOld).toBe(false)
  })

  it('ignores a call answer nobody asked for, and opening the live call just returns to live', () => {
    const engine = useEngineStore()
    const calls = useCallsStore()
    engine.handle({ type: 'message', message: msg('1', 'x', { call_id: 'live' }) })
    engine.handle({ type: 'call', id: 'other', started_at: '', messages: [] })
    expect(calls.viewing).toBeNull()
    calls.open('live')
    expect(calls.isViewingOld).toBe(false)
    expect(sent.some((m) => m.type === 'get_call')).toBe(false)
  })

  it('deleting the open call goes back to live; search filters by title', () => {
    const calls = useCallsStore()
    calls.setItems([
      { id: 'a', started_at: '2026-01-01T10:00:00+00:00', title: 'Garden plans', message_count: 2 },
      { id: 'b', started_at: '2026-01-02T10:00:00+00:00', title: 'Release notes', message_count: 3 },
    ])
    calls.query = 'garden'
    expect(calls.filtered.map((c) => c.id)).toEqual(['a'])
    calls.open('a')
    calls.remove('a')
    expect(sent[sent.length - 1]).toEqual({ type: 'delete_call', id: 'a' })
    expect(calls.isViewingOld).toBe(false)
    expect(calls.items.map((c) => c.id)).toEqual(['b'])
  })

  it('starting a call clears the live view and leaves an old call', () => {
    const engine = useEngineStore()
    const conv = useConversationStore()
    const calls = useCallsStore()
    engine.handle({ type: 'status', state: 'off' })
    engine.handle({ type: 'message', message: msg('1', 'x') })
    calls.viewingId = 'old'
    engine.startCall()
    expect(conv.messages).toEqual([])
    expect(calls.isViewingOld).toBe(false)
    expect(sent[sent.length - 1]).toEqual({ type: 'start_call' })
  })
})

describe('engine state and agents', () => {
  it('tracks status and level, and only sends text during a call', () => {
    const engine = useEngineStore()
    engine.handle({ type: 'status', state: 'off' })
    expect(engine.sendText('hi')).toBe(false)
    engine.handle({ type: 'status', state: 'listening' })
    engine.handle({ type: 'level', mic: 7 })
    expect(engine.level).toBe(1)
    expect(engine.sendText('  hi  ')).toBe(true)
    expect(sent[sent.length - 1]).toEqual({ type: 'send_text', text: 'hi' })
    engine.handle({ type: 'status', state: 'off' })
    expect(engine.level).toBe(0)
  })

  it('groups agents blocked first, with finished ones under stopped, and searches them', () => {
    const a = useAgentsStore()
    const base = { folder: 'f', kind: 'background' as const }
    a.set([
      { ...base, id: '1', name: 'i', project: 'p', status: 'idle', started_at: '2026-01-01T10:00:00+00:00' },
      { ...base, id: '2', name: 'b', project: 'p', status: 'blocked', started_at: '2026-01-01T10:00:00+00:00' },
      { ...base, id: '3', name: 'u', project: 'p', status: 'busy', started_at: '2026-01-01T09:00:00+00:00' },
      { ...base, id: '4', name: 'u2', project: 'p', status: 'busy', started_at: '2026-01-01T11:00:00+00:00' },
      { ...base, id: '5', name: 'd', project: 'orchard', status: 'done', started_at: '2026-01-01T11:00:00+00:00' },
      { ...base, id: '6', name: 'f', project: 'orchard', status: 'failed', started_at: '2026-01-01T10:00:00+00:00' },
    ], null, null)
    expect(a.groups.map((g) => g.group)).toEqual(['blocked', 'busy', 'stopped', 'idle'])
    expect(a.groups[2].agents.map((x) => x.id)).toEqual(['5', '6'])
    expect(a.groups[1].agents.map((x) => x.id)).toEqual(['4', '3'])
    expect(a.blockedCount).toBe(1)
    a.query = 'ORCH f'
    expect(a.groups.map((g) => g.agents.map((x) => x.id))).toEqual([['6']])
  })

  it('marks the engine crashed on exit and fatal on a fatal error', async () => {
    const engine = useEngineStore()
    await engine.init({
      kind: 'mock',
      connect: async (h) => { h.onExit({ code: 1, stderr: ['boom'] }); return { running: true } },
      send: async () => {},
      restart: async () => {},
    })
    expect(engine.crash?.stderr).toEqual(['boom'])
    expect(engine.dead).toBe(true)
    engine.crash = null
    engine.handle({ type: 'error', message: 'no model', fatal: true })
    expect(engine.fatal).toBe('no model')
  })
})

describe('memory', () => {
  const note = (id: string, text: string, day: number) => ({ id, text, time: new Date(2026, 0, day).toISOString() })
  const memory = (notes = [note('1', 'Beta demo on Friday.', 1), note('2', 'Alpha is the garden app.', 2)], error: string | null = null) =>
    ({ type: 'memory', notes, feedback: [{ about: 'page', comments: ['Too dark.'], time: note('', '', 1).time }], error })
  const show = () => mount(MemoryEditor, { attachTo: document.body, global: { components: { AppIcon } } })

  it('searches and sorts the notes, and keeps the order chosen', async () => {
    const engine = useEngineStore()
    const m = useMemoryStore()
    engine.handle(memory())
    expect(m.shown.map((n) => n.id)).toEqual(['2', '1'])
    m.sort = 'text'
    await Promise.resolve()
    expect(m.shown.map((n) => n.id)).toEqual(['2', '1'])
    m.sort = 'oldest'
    m.query = 'demo FRI'
    expect(m.shown.map((n) => n.id)).toEqual(['1'])
    await Promise.resolve()
    setActivePinia(createPinia())
    expect(useMemoryStore().sort).toBe('oldest')
  })

  it('keeps what was typed until the engine has saved it', async () => {
    const engine = useEngineStore()
    engine.handle(memory([]))
    const w = show()
    const box = w.get<HTMLInputElement>('.add input')
    await box.setValue('  My  note ')
    await w.get('.add').trigger('submit')
    expect(sent).toEqual([{ type: 'save_note', text: 'My note' }])
    engine.handle({ type: 'error', message: 'refused', fatal: false })
    await w.vm.$nextTick()
    expect(box.element.value).toBe('  My  note ')
    engine.handle(memory([note('1', 'My note', 1)]))
    await w.vm.$nextTick()
    expect(box.element.value).toBe('')
    w.unmount()
  })

  it('changes a note, and deletes only after a confirmation', async () => {
    const engine = useEngineStore()
    engine.handle(memory())
    const w = show()
    await w.get('[aria-label^="Change: Alpha"]').trigger('click')
    await w.get('.edit-box').setValue('Alpha is the old app.')
    await w.get('.edit').trigger('submit')
    await w.get('[aria-label^="Delete: Beta"]').trigger('click')
    expect(sent).toEqual([{ type: 'save_note', text: 'Alpha is the old app.', id: '2' }])
    await w.get('.confirm .btn-danger').trigger('click')
    expect(sent[1]).toEqual({ type: 'delete_notes', ids: ['1'] })
    await w.get('[aria-label^="Discard the feedback"]').trigger('click')
    await w.get('.list .btn-danger').trigger('click')
    expect(sent[2]).toEqual({ type: 'drop_feedback', about: 'page' })
    w.unmount()
  })

  it('shows a file that cannot be read instead of an empty list', () => {
    useEngineStore().handle(memory([], 'The memory file cannot be read.'))
    const w = show()
    expect(w.get('[role="alert"]').text()).toContain('cannot be read')
    expect(w.find('.add').exists()).toBe(false)
    w.unmount()
  })
})

describe('copy formatting', () => {
  const t = new Date(2026, 0, 5, 10, 32).toISOString()
  const list: Message[] = [
    { id: '1', call_id: 'c', role: 'notice', text: 'Call started', time: t, final: true, interrupted: false },
    { id: '2', call_id: 'c', role: 'user', text: 'Hello', time: t, final: true, interrupted: false },
    { id: '3', call_id: 'c', role: 'assistant', text: 'Hi, how can I\nhelp?', time: t, final: true, interrupted: true },
    { id: '4', call_id: 'c', role: 'assistant', text: '   ', time: t, final: false, interrupted: false },
  ]

  it('formats readable text and skips empty messages', () => {
    const out = messagesToText(list, { title: 'Test call' })
    expect(out).toBe(['Test call', '', '[Call started]', '', 'You (10:32):', 'Hello', '', 'Claude (10:32) [interrupted]:', 'Hi, how can I\nhelp?', ''].join('\n'))
  })

  it('formats Markdown with a heading, bold speakers and a quoted notice', () => {
    const out = messagesToMarkdown(list, { title: 'Test call' })
    expect(out).toContain('# Test call')
    expect(out).toContain('> Call started')
    expect(out).toContain('**You** · 10:32\n\nHello')
    expect(out).toContain('**Claude** · 10:32 · *interrupted*\n\nHi, how can I\nhelp?')
    expect(out.endsWith('\n')).toBe(true)
  })
})

describe('updates', () => {
  const event = (id: string, kind = 'sent') => ({ id, kind, title: `T${id}`, text: 'x', time: new Date(2026, 0, 5).toISOString() })

  it('lists the newest first and adds new ones once', () => {
    const engine = useEngineStore()
    engine.handle({ type: 'events', items: [event('1'), event('2')] })
    engine.handle({ type: 'event', event: event('3', 'reply') })
    engine.handle({ type: 'event', event: event('3', 'reply') })
    expect(useUpdatesStore().items.map((e) => e.id)).toEqual(['3', '2', '1'])
  })

  it('searches, filters and sorts', () => {
    const u = useUpdatesStore()
    u.set([event('1'), event('2', 'reply'), event('3', 'reply')] as AppEvent[])
    expect(u.filtered).toBe(false)
    u.kind = 'reply'
    u.oldestFirst = true
    expect(u.shown.map((e) => e.id)).toEqual(['2', '3'])
    u.query = 't3 X'
    expect(u.shown.map((e) => e.id)).toEqual(['3'])
    u.showAll()
    expect(u.shown).toHaveLength(3)
  })

  it('clears the given ones and tells the engine which', () => {
    const u = useUpdatesStore()
    u.set([event('1'), event('2'), event('3')] as AppEvent[])
    u.clear(['2'])
    expect(u.items.map((e) => e.id)).toEqual(['3', '1'])
    expect(sent).toEqual([{ type: 'clear_updates', ids: ['2'] }])
  })

  it('counts what came in since the list was last on screen, also after clearing', () => {
    const u = useUpdatesStore()
    u.set([event('1'), event('2')] as AppEvent[])
    expect(u.unseen).toBe(2)
    u.markSeen()
    u.add(event('3') as AppEvent)
    expect(u.unseen).toBe(1)
    u.clear(['2'])
    expect(u.unseen).toBe(1)
    u.clear(['1', '3'])
    expect(u.unseen).toBe(0)
  })

  it('copies a sent message with its title', () => {
    const out = messagesToText([msg('1', 'Go on.', { role: 'notice', kind: 'sent', title: 'Sent to Dispatcher', final: true })])
    expect(out).toContain('[Sent to Dispatcher: Go on.]')
  })
})
