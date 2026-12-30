<template>
  <div v-if="up.notice" class="banner" role="status">
    <span v-if="up.notice === 'working'" class="spinner" aria-hidden="true"></span>
    <AppIcon v-else :path="mdiArrowUpCircleOutline" :size="18" class="icon" />

    <template v-if="up.notice === 'working'">
      <span class="text">{{ up.progressText }}</span>
      <button v-if="up.phase !== 'installing'" type="button" @click="up.cancel()">Cancel</button>
    </template>

    <template v-else-if="up.notice === 'ready'">
      <span class="text">Voxomata {{ up.version }} is ready. {{ engine.inCall ? 'You can restart after the call.' : 'It is installed when you restart or close the app.' }}</span>
      <button type="button" class="btn-primary" :disabled="engine.inCall" @click="up.install()">Restart now</button>
      <button type="button" @click="ui.showSettings()">What's new</button>
    </template>

    <template v-else>
      <span class="text">
        <template v-if="up.status?.error">The update to {{ up.version }} did not work.</template>
        <template v-else>Voxomata {{ up.version }} is available.</template>
      </span>
      <button v-if="up.status?.can_install" type="button" class="btn-primary" @click="up.update()">{{ up.status.error ? 'Try again' : 'Update' }}</button>
      <button type="button" @click="ui.showSettings()">{{ up.status?.error ? 'Details' : "What's new" }}</button>
    </template>

    <button v-if="up.notice !== 'working'" type="button" class="icon-btn btn-ghost" aria-label="Close this notice" title="Close" @click="up.dismiss()">
      <AppIcon :path="mdiClose" :size="15" />
    </button>
  </div>
</template>

<script setup lang="ts">
import { mdiArrowUpCircleOutline, mdiClose } from '@mdi/js'
import { useAppUpdateStore } from '@/stores/appUpdate'
import { useEngineStore } from '@/stores/engine'
import { useUIStore } from '@/stores/ui'

const up = useAppUpdateStore()
const engine = useEngineStore()
const ui = useUIStore()
</script>

<style scoped>
.banner { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 10px; padding: 7px 14px; flex-shrink: 0; font-size: 13px; background: var(--accent-soft); border-bottom: 1px solid var(--border-color); }
.icon { color: var(--accent-color); flex-shrink: 0; }
.text { flex: 1; min-width: 180px; }
.spinner { width: 15px; height: 15px; border-radius: 50%; border: 2px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
.banner button:not(.icon-btn) { padding: 4px 12px; }
</style>
