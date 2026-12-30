<template>
  <section class="group" aria-labelledby="g-updates">
    <h2 id="g-updates">Updates</h2>
    <div class="row">
      <div>
        <div class="label">Voxomata {{ up.status?.version }}</div>
        <p class="help" role="status">{{ state }}</p>
      </div>
      <button v-if="up.phase === 'ready'" type="button" class="btn-primary" :disabled="engine.inCall" @click="up.install()">Restart now</button>
      <button v-else-if="up.phase === 'downloading' || up.phase === 'preparing'" type="button" @click="up.cancel()">Cancel</button>
      <button v-else-if="up.phase === 'available' && up.status?.can_install" type="button" class="btn-primary" @click="up.update()">{{ up.status.error ? 'Try again' : 'Update' }}</button>
      <button v-else type="button" :disabled="up.phase === 'checking' || up.phase === 'installing'" @click="up.check()">Check now</button>
    </div>
    <div v-if="up.phase === 'downloading'" class="bar" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="up.percent"><span :style="{ width: `${up.percent}%` }"></span></div>
    <p v-if="up.status?.error" class="error" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="14" /> {{ up.status.error }}</p>

    <div v-if="up.status?.can_install" class="row">
      <div>
        <label id="auto-update-label" for="auto-update" class="label">Update automatically</label>
        <p id="auto-update-help" class="help">Gets a new version from GitHub in the background. It is installed when you restart or close the app, never during a call. If this is off, the app only tells you.</p>
      </div>
      <button id="auto-update" type="button" role="switch" class="switch" :class="{ on: up.auto }" :aria-checked="up.auto" aria-describedby="auto-update-help" @click="up.setAuto(!up.auto)">
        <span class="knob"></span><span class="sr-only">{{ up.auto ? 'On' : 'Off' }}</span>
      </button>
    </div>
    <p v-else-if="up.status" class="help source">This copy was built from source, so the app does not change it. To update, pull the new code and build it again.</p>

    <div v-if="release" class="notes">
      <div class="label">New in {{ release.version }} <span v-if="release.date" class="help">{{ formatDate(release.date) }}</span></div>
      <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown turns HTML into text -->
      <div class="markdown" @click="onNotesClick" v-html="renderMarkdown(release.notes || 'No notes.')"></div>
      <button type="button" class="btn-ghost" @click="copy(release.page)"><AppIcon :path="mdiContentCopy" :size="14" /> Copy the link to this release</button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { mdiAlertCircleOutline, mdiContentCopy } from '@mdi/js'
import { useAppUpdateStore } from '@/stores/appUpdate'
import { useEngineStore } from '@/stores/engine'
import { useUIStore } from '@/stores/ui'
import { copyText } from '@/utils/clipboard'
import { ago, formatDate } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'

const up = useAppUpdateStore()
const engine = useEngineStore()
const ui = useUIStore()
const release = computed(() => up.status?.release)

const state = computed(() => {
  const checked = up.status?.checked ? ` Checked ${ago(new Date(up.status.checked).toISOString())}.` : ''
  switch (up.phase) {
    case 'checking': return 'Looking for a new version…'
    case 'available': return `Version ${up.version} is available.${checked}`
    case 'ready': return `Version ${up.version} is ready. ${engine.inCall ? 'You can restart after the call.' : 'It is installed when you restart or close the app.'}`
    case 'idle': return checked ? `This is the newest version.${checked}` : 'Not checked yet.'
    default: return up.progressText
  }
})

async function copy(text: string) {
  const done = await copyText(text)
  ui.notify(done ? 'Link copied' : 'Could not copy the link', done ? 'success' : 'error')
}
/** A link would replace the app with a web page, so it is copied. */
function onNotesClick(e: MouseEvent) {
  const link = (e.target as HTMLElement).closest('a')
  if (!link) return
  e.preventDefault()
  copy(link.href)
}
</script>

<style scoped>
.group { margin-bottom: 22px; padding: 6px 20px 14px; border: 1px solid var(--border-color); border-radius: var(--radius-lg); background: var(--bg-card); }
h2 { padding: 12px 0 4px; font-size: 16px; margin: 0; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 10px 0; }
.row > button { flex-shrink: 0; }
.label { font-size: 14px; font-weight: 600; }
.help { margin: 2px 0 0; font-size: 12.5px; font-weight: 400; color: var(--text-secondary); }
.source { padding: 4px 0 10px; }
.bar { height: 5px; margin: 0 0 10px; border-radius: 3px; overflow: hidden; background: var(--bg-tertiary); }
.bar span { display: block; height: 100%; background: var(--accent-color); transition: width var(--transition-normal); }
.error { display: flex; align-items: center; gap: 6px; margin: 0 0 8px; padding: 7px 10px; border-radius: var(--radius-md); background: var(--error-soft); color: var(--error-color); font-size: 12.5px; overflow-wrap: anywhere; }
.notes { margin-top: 6px; padding-top: 12px; border-top: 1px solid var(--border-color); }
.notes .btn-ghost { display: inline-flex; align-items: center; gap: 6px; margin-left: -8px; padding: 5px 8px; font-size: 12.5px; }
.markdown { margin: 6px 0; font-size: 13px; line-height: 1.5; max-height: 260px; overflow-y: auto; overflow-wrap: anywhere; user-select: text; }
.markdown :deep(:is(p, ul, ol)) { margin: 0 0 6px; }
.markdown :deep(:is(ul, ol)) { padding-left: 20px; }
.markdown :deep(a) { color: var(--accent-color); }
@media (max-width: 640px) { .group { padding: 4px 12px 10px; } }
</style>
