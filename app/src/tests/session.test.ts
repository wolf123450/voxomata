import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import type { Agent, EngineMessage, SessionItem } from '@/types'
import { setSender } from '@/utils/link'
import { renderMarkdown } from '@/utils/markdown'
import { useAgentsStore } from '@/stores/agents'
import { useCallsStore } from '@/stores/calls'
import { useEngineStore } from '@/stores/engine'
import { useSessionStore } from '@/stores/session'
import { useShortcuts } from '@/utils/shortcuts'
import { useTranscript } from '@/utils/transcript'
import AgentsList from '@/components/AgentsList.vue'
import SessionView from '@/components/SessionView.vue'
import AppIcon from '@/components/AppIcon.vue'

let sent: EngineMessage[]
const agent = (id: string, status: Agent['status'] = 'busy'): Agent => ({ id, name: `Agent ${id}`, project: 'p', folder: 'f', kind: 'background', status, started_at: '2026-12-30T10:00:00Z' })
const said = (id: string, text: string, role: SessionItem['role'] = 'assistant'): SessionItem => ({ id, role, text, time: '2026-12-30T10:00:00Z' })
const step = (id: string, extra: Partial<SessionItem> = {}): SessionItem => ({ ...said(id, '', 'tool'), name: 'Bash', about: 'tests', input: 'npm test', output: '', state: 'running', ...extra })
const answer = (id: string, items: SessionItem[], extra = {}) => useEngineStore().handle({ type: 'session', id, items, more: false, started_here: true, can_send: true, ...extra })
const show = (c: typeof SessionView | typeof AgentsList, props = {}) => mount(c as typeof SessionView, { props, global: { components: { AppIcon } } })

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
  sent = []
  setSender((m) => sent.push(m))
  useAgentsStore().set([agent('a'), agent('b', 'blocked')], null, null)
})
afterEach(() => setSender(null))

describe('session', () => {
  it('opens from the agents list and ignores answers for another session', async () => {
    const s = useSessionStore()
    await show(AgentsList, { now: Date.now() }).findAll('button.name')[1].trigger('click')
    expect(sent[sent.length - 1]).toEqual({ type: 'open_session', id: 'a' })
    answer('b', [said('1', 'wrong')])
    expect(s.items).toEqual([])
    answer('a', [said('1', 'right')])
    expect(s.items[0].text).toBe('right')
  })

  it('replaces changed items, adds new ones at the end and older ones in front', () => {
    const s = useSessionStore()
    s.open('a')
    answer('a', [step('t'), said('1', 'x')], { more: true })
    const h = useEngineStore().handle
    h({ type: 'session_items', id: 'a', older: false, more: true, items: [step('t', { state: 'done' }), said('2', 'y')] })
    s.older()
    s.older()
    expect(sent.filter((m) => m.type === 'older_items')).toHaveLength(1)
    h({ type: 'session_items', id: 'a', older: true, more: false, items: [said('0', 'w')] })
    expect(s.items.map((i) => i.id)).toEqual(['0', 't', '1', '2'])
    expect(s.items[1].state).toBe('done')
    expect(s.more || s.loadingOlder).toBe(false)
  })

  it('hides steps but not questions, searches, and copies only what was said', () => {
    const s = useSessionStore()
    s.open('a')
    answer('a', [said('1', 'Alpha'), step('t'), step('q', { questions: [{ question: 'Which?', options: [] }] })])
    s.steps = false
    expect(s.shown.map((i) => i.id)).toEqual(['1', 'q'])
    s.steps = true
    s.query = 'npm'
    expect(s.shown.map((i) => i.id)).toEqual(['t', 'q'])
    expect(useTranscript().messages.value.map((m) => m.text)).toEqual(['Alpha'])
    expect(useTranscript().meta.value.title).toBe('Agent a')
  })

  it('keeps what you typed until it has arrived, and per session', async () => {
    const s = useSessionStore()
    s.open('b')
    answer('b', [])
    const w = show(SessionView)
    await w.find('textarea').setValue('Yes, do it')
    await w.find('form').trigger('submit')
    await w.find('form').trigger('submit')
    expect(sent.filter((m) => m.type === 'send_to_session')).toEqual([{ type: 'send_to_session', id: 'b', text: 'Yes, do it' }])
    useEngineStore().handle({ type: 'session_sent', id: 'b', error: 'It is not open.' })
    await flushPromises()
    expect(w.text()).toContain('It is not open.')
    expect(s.drafts.b).toBe('Yes, do it')
    s.open('a')
    await flushPromises()
    expect(w.find('textarea').element.value).toBe('')
    expect(w.text()).not.toContain('It is not open.')
    s.open('b')
    s.send()
    useEngineStore().handle({ type: 'session_sent', id: 'b', error: null })
    expect(s.drafts.b).toBe('')
  })

  it('says when a session is gone, cannot be read or waits elsewhere', async () => {
    const s = useSessionStore()
    s.open('b')
    answer('b', [said('1', 'x')], { started_here: false })
    const w = show(SessionView)
    expect(w.text()).toContain('Answer its question or permission prompt where that session runs')
    useAgentsStore().set([], null, null)
    await flushPromises()
    expect(w.text()).toContain('Not running')
    expect(w.text()).toContain('Agent b')
    expect(w.find('textarea').element.disabled).toBe(true)
    useEngineStore().handle({ type: 'session_problem', id: 'b', error: 'Cannot read it.' })
    await flushPromises()
    expect(w.find('[role=alert]').text()).toContain('Cannot read it.')
  })

  it('closes with Esc, but not while the app speaks or you type', () => {
    const s = useSessionStore()
    const w = mount({ setup: () => (useShortcuts(), () => null) })
    const esc = (el: EventTarget) => el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    s.open('a')
    useEngineStore().handle({ type: 'status', state: 'speaking' })
    esc(document.body)
    expect(s.id).toBe('a')
    useEngineStore().handle({ type: 'status', state: 'listening' })
    const field = document.body.appendChild(document.createElement('textarea'))
    esc(field)
    expect(s.id).toBe('a')
    esc(document.body)
    expect(s.id).toBeNull()
    field.remove()
    w.unmount()
  })

  it('makes way for a past call and closes in the engine', () => {
    const s = useSessionStore()
    s.open('a')
    useCallsStore().open('c1')
    expect(s.id).toBeNull()
    expect(sent.map((m) => m.type)).toEqual(['open_session', 'close_session', 'get_call'])
  })

  it('shows Markdown without running anything in it', () => {
    const html = renderMarkdown('**a** <img src=x onerror=alert(1)> [x](javascript:alert(1)) ![p](https://e.com/p.png)\n\n| a |\n| - |\n| b |')
    const el = document.createElement('div')
    el.innerHTML = html
    expect(el.querySelector('strong')?.textContent).toBe('a')
    expect(el.querySelector('td')).toBeTruthy()
    expect(el.querySelector('img, script')).toBeNull()
    expect([...el.querySelectorAll('a')].every((a) => a.href.startsWith('https:'))).toBe(true)
  })
})
