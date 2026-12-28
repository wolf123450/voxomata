const PREFIX = 'voxomata_'
const OLD_PREFIX = 'claudevoice_' // from before the app was renamed
const CARRIED_OVER = PREFIX + 'carried_over'

/** Copy the preferences saved under the app's old name, once. The old ones stay. */
export function carryOver() {
  try {
    if (localStorage.getItem(CARRIED_OVER) !== null) return
    const old = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i)!).filter((k) => k.startsWith(OLD_PREFIX))
    for (const key of old) {
      const name = PREFIX + key.slice(OLD_PREFIX.length)
      if (localStorage.getItem(name) === null) localStorage.setItem(name, localStorage.getItem(key)!)
    }
    localStorage.setItem(CARRIED_OVER, 'true')
  } catch {
    /* storage may be unavailable */
  }
}

// Here, because the stores read their preferences as soon as they are created.
carryOver()

export function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(PREFIX + key)
    return raw === null ? fallback : (JSON.parse(raw) as T)
  } catch {
    return fallback
  }
}

export function save(key: string, value: unknown) {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    /* storage may be unavailable */
  }
}
