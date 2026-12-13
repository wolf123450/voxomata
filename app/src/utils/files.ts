import { isTauri } from '@/transport'

/** Save text to a file the user picks. Returns the path/name, or null if cancelled. */
export async function saveTextFile(defaultName: string, text: string): Promise<string | null> {
  if (isTauri) {
    const { save } = await import('@tauri-apps/plugin-dialog')
    const { writeTextFile } = await import('@tauri-apps/plugin-fs')
    const ext = defaultName.split('.').pop() || 'txt'
    const path = await save({ defaultPath: defaultName, filters: [{ name: ext.toUpperCase(), extensions: [ext] }] })
    if (!path) return null
    await writeTextFile(path, text)
    return path
  }
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = defaultName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return defaultName
}

/** Ask for a folder. Returns null in a plain browser or if cancelled. */
export async function pickFolder(): Promise<string | null> {
  if (!isTauri) return window.prompt('Folder path') || null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const r = await open({ directory: true, multiple: false })
  return typeof r === 'string' ? r : null
}
