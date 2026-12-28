import { beforeEach, expect, it } from 'vitest'
import { carryOver, load, save } from '@/utils/storage'

beforeEach(() => localStorage.clear())

it('copies preferences saved under the old name and keeps the old ones', () => {
  localStorage.setItem('claudevoice_theme', '"light"')
  localStorage.setItem('claudevoice_sidebar', 'false')
  localStorage.setItem('unrelated', '1')
  save('sidebar', true) // already chosen under the new name
  carryOver()
  expect(load('theme', 'dark')).toBe('light')
  expect(load('sidebar', false)).toBe(true)
  expect(localStorage.getItem('claudevoice_theme')).toBe('"light"')
  expect(localStorage.getItem('voxomata_unrelated')).toBeNull()
})

it('copies them only once', () => {
  carryOver()
  localStorage.setItem('claudevoice_theme', '"light"')
  carryOver()
  expect(load('theme', 'dark')).toBe('dark')
})
