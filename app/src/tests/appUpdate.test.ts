import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import type { UpdateStatus } from '@/types'
import type { Updater } from '@/transport/updater'
import { CHECK_EVERY_MS, FIRST_CHECK_MS, useAppUpdateStore } from '@/stores/appUpdate'
import { useEngineStore } from '@/stores/engine'
import { useUIStore } from '@/stores/ui'
import UpdateBanner from '@/components/UpdateBanner.vue'
import UpdateSettings from '@/components/settings/UpdateSettings.vue'
import AppIcon from '@/components/AppIcon.vue'

const RELEASE = { version: '0.2.0', notes: '- Better <b>notes</b>', page: 'https://example.test/r', date: '2026-12-30T00:00:00Z' }

/** An updater whose steps succeed at once, unless told otherwise. */
function fake(over: Partial<UpdateStatus> = {}) {
  let emit: (s: UpdateStatus) => void
  let status: UpdateStatus = { version: '0.1.0', can_install: true, phase: 'idle', release: null, progress: 0, step: '', error: null, checked: null, ...over }
  const set = (s: Partial<UpdateStatus>) => emit((status = { ...status, ...s }))
  const u = {
    connect: vi.fn(async (f: typeof emit) => { emit = f; emit(status) }),
    check: vi.fn(async () => set({ phase: 'available', release: RELEASE, checked: Date.now(), error: null })),
    prepare: vi.fn(async () => set({ phase: 'ready' })),
    cancel: vi.fn(async () => {}),
    install: vi.fn(async () => {}),
  } satisfies Updater
  return { u, set }
}
const show = (c: typeof UpdateBanner | typeof UpdateSettings) => mount(c, { global: { components: { AppIcon } } })
const press = (w: ReturnType<typeof show>, text: string) => w.findAll('button').find((b) => b.text() === text)!.trigger('click')

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

describe('updates of the app', () => {
  it('gets a new version by itself, and leaves the restart to the user', async () => {
    const { u } = fake()
    const up = useAppUpdateStore()
    await up.init(u)
    expect(u.check).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(FIRST_CHECK_MS)
    expect(u.prepare).toHaveBeenCalledOnce()
    expect(up.notice).toBe('ready')
    expect(u.install).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(CHECK_EVERY_MS)
    expect(u.check).toHaveBeenCalledTimes(2)
  })

  it('only tells the user when automatic updates are off', async () => {
    const { u } = fake()
    const up = useAppUpdateStore()
    up.setAuto(false)
    await up.init(u)
    await up.check()
    expect(u.prepare).not.toHaveBeenCalled()
    const w = show(UpdateBanner)
    expect(w.text()).toContain('Voxomata 0.2.0 is available.')
    await press(w, 'Update')
    await flushPromises()
    expect(w.text()).toContain('0.2.0 is ready')
    setActivePinia(createPinia())
    expect(useAppUpdateStore().auto).toBe(false) // remembered
  })

  it('never installs in a copy built from source', async () => {
    const { u } = fake({ can_install: false })
    const up = useAppUpdateStore()
    await up.init(u)
    await up.check()
    expect(u.prepare).not.toHaveBeenCalled()
    expect(up.notice).toBe('available')
    const w = show(UpdateSettings)
    expect(w.text()).toContain('built from source')
    expect(w.findAll('button').map((b) => b.text())).not.toContain('Update')
  })

  it('does not restart during a call', async () => {
    const { u } = fake({ phase: 'ready', release: RELEASE })
    const up = useAppUpdateStore()
    await up.init(u)
    useEngineStore().state = 'listening'
    const w = show(UpdateBanner)
    expect(w.text()).toContain('after the call')
    expect(w.find('.btn-primary').attributes('disabled')).toBeDefined()
    await up.install()
    expect(u.install).not.toHaveBeenCalled()
    useEngineStore().state = 'off'
    await up.install()
    expect(u.install).toHaveBeenCalledOnce()
  })

  it('stays quiet when an automatic update fails, but shows why in the settings', async () => {
    const { u, set } = fake()
    u.prepare.mockImplementation(async () => set({ phase: 'available', error: 'No space left' }))
    const up = useAppUpdateStore()
    await up.init(u)
    await up.check()
    expect(up.notice).toBeNull()
    expect(show(UpdateSettings).text()).toContain('No space left')
    await up.update()
    expect(up.notice).toBe('available')
    expect(show(UpdateBanner).text()).toContain('did not work')
  })

  it('shows progress that can be cancelled when the user asked for it', async () => {
    const { u, set } = fake({ phase: 'available', release: RELEASE })
    u.prepare.mockImplementation(async () => { set({ phase: 'downloading', progress: 0.42 }); await new Promise(() => {}) })
    const up = useAppUpdateStore()
    await up.init(u)
    up.update()
    await flushPromises()
    const w = show(UpdateBanner)
    expect(w.text()).toContain('Downloading 0.2.0: 42%')
    await press(w, 'Cancel')
    expect(u.cancel).toHaveBeenCalledOnce()
  })

  it('keeps a closed notice closed, until there is something new', async () => {
    const { u, set } = fake({ phase: 'ready', release: RELEASE })
    const up = useAppUpdateStore()
    await up.init(u)
    up.dismiss()
    expect(up.notice).toBeNull()
    set({ release: { ...RELEASE, version: '0.3.0' } })
    expect(up.notice).toBe('ready')
  })

  it('says when an install fails, and after one that worked', async () => {
    const { u } = fake({ phase: 'ready', release: RELEASE })
    u.install.mockRejectedValue('Could not move voice')
    const up = useAppUpdateStore()
    await up.init(u)
    await up.install()
    expect(useUIStore().notification?.message).toContain('Could not move voice')

    setActivePinia(createPinia())
    await useAppUpdateStore().init(fake({ version: '0.2.0' }).u)
    expect(useUIStore().notification?.message).toBe('Voxomata is now version 0.2.0.')
  })

  it('shows HTML in the notes as text', async () => {
    const up = useAppUpdateStore()
    await up.init(fake({ phase: 'available', release: RELEASE }).u)
    const w = show(UpdateSettings)
    expect(w.find('.markdown b').exists()).toBe(false)
    expect(w.text()).toContain('<b>notes</b>')
  })
})
