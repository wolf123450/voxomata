import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount } from '@vue/test-utils'
import type { EngineMessage, SettingField as Field } from '@/types'
import { setSender } from '@/utils/link'
import { keys } from '@/utils/platform'
import { useSettingsStore, SET_DEBOUNCE_MS } from '@/stores/settings'
import SettingField from '@/components/settings/SettingField.vue'
import AppIcon from '@/components/AppIcon.vue'

const agent = (text: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(text)
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15'

let sent: EngineMessage[]
beforeEach(() => {
  setActivePinia(createPinia())
  sent = []
  setSender((m) => sent.push(m))
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('on a Mac', () => {
  it('writes shortcuts with the command key', () => {
    agent(MAC)
    expect(keys('Ctrl+Shift+Y')).toBe('⌘+Shift+Y')
    expect(keys('Esc')).toBe('Esc')
    agent('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')
    expect(keys('Ctrl+Shift+Y')).toBe('Ctrl+Shift+Y')
  })

  it.each([[MAC, 0], ['Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 3]])('leaves the window buttons to the system: %s', async (ua, buttons) => {
    agent(ua)
    vi.stubGlobal('__TAURI_INTERNALS__', {})
    vi.doMock('@tauri-apps/api/window', () => ({ getCurrentWindow: () => ({ isMaximized: async () => false, onResized: async () => () => {} }) }))
    vi.resetModules()
    const { default: TitleBar } = await import('@/components/TitleBar.vue')
    const w = mount(TitleBar, { global: { components: { AppIcon } } })
    await vi.dynamicImportSettled()
    expect(w.find('[data-tauri-drag-region]').exists()).toBe(true)
    expect(w.findAll('button')).toHaveLength(buttons)
  })
})

describe('a choice that takes other values', () => {
  const field = (value: string | null, custom = true): Field => ({
    key: 'model', label: 'Model', type: 'choice', default: 'a', value, custom,
    options: [{ value: 'a', label: 'Model A' }, { value: 'b', label: 'Model B' }],
  })
  function open(f: Field) {
    useSettingsStore().apply([{ id: 'claude', label: 'Claude', fields: [f] }])
    return mount(SettingField, { props: { field: f }, global: { components: { AppIcon } } })
  }
  const values = () => { vi.advanceTimersByTime(SET_DEBOUNCE_MS); return sent.map((m) => m.values) }

  it('sends a typed name only once it is there', async () => {
    const w = open(field('a'))
    expect(w.find('input').exists()).toBe(false)
    await w.find('select').setValue('-1')
    expect(values()).toEqual([])
    await w.find('input').setValue(' my-team/sonnet ')
    expect(values()).toEqual([{ model: 'my-team/sonnet' }])
    expect((w.find('input').element as HTMLInputElement).value).toBe('my-team/sonnet')
  })

  it('shows a typed name, and goes back to the list', async () => {
    const w = open(field('my-team/sonnet'))
    expect((w.find('input').element as HTMLInputElement).value).toBe('my-team/sonnet')
    await w.find('select').setValue('1')
    expect(values()).toEqual([{ model: 'b' }])
    expect(w.find('input').exists()).toBe(false)
  })

  it('is offered only where the engine allows it', () => {
    expect(open(field('a', false)).text()).not.toContain('Other')
  })
})
