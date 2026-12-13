// Makes the app's icon files from public/icon.svg (main and light theme) and public/icon-dark.svg (dark theme).
// Run in app/: npm run icons
import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const cli = join('node_modules', '@tauri-apps', 'cli', 'tauri.js')
const out = join('src-tauri', 'icons')
const work = mkdtempSync(join(tmpdir(), 'icons-'))
const render = (svg, name) => {
  const dir = join(work, name)
  execFileSync(process.execPath, [cli, 'icon', svg, '-o', dir], { stdio: 'inherit' })
  return dir
}
try {
  const main = render('public/icon.svg', 'main')
  for (const f of ['32x32.png', '128x128.png', '128x128@2x.png', 'icon.icns', 'icon.ico', 'icon.png']) copyFileSync(join(main, f), join(out, f))
  // The window icon that follows the app's theme (src-tauri/src/lib.rs).
  copyFileSync(join(main, '128x128.png'), join(out, 'window-light.png'))
  copyFileSync(join(render('public/icon-dark.svg', 'dark'), '128x128.png'), join(out, 'window-dark.png'))
} finally {
  rmSync(work, { recursive: true, force: true })
}
