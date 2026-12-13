<template>
  <div class="problem" role="alert">
    <div class="icon"><AppIcon :path="mdiAlertOctagonOutline" :size="32" /></div>
    <h2>{{ engine.fatal ? 'The voice engine cannot go on' : 'The voice engine stopped' }}</h2>
    <p v-if="engine.fatal" class="lead">{{ engine.fatal }}</p>
    <p v-else class="lead">
      The part that listens and speaks is not running<span v-if="engine.crash?.code != null"> (exit code {{ engine.crash.code }})</span>.
      Your earlier calls are safe.
    </p>
    <details v-if="engine.crash && engine.crash.stderr.length" class="log" open>
      <summary>Last lines of the engine log</summary>
      <pre>{{ engine.crash.stderr.join('\n') }}</pre>
    </details>
    <p v-if="engine.crash?.log_path" class="hint">Full log: <code>{{ engine.crash.log_path }}</code></p>
    <button type="button" class="btn-primary" :disabled="restarting" @click="restart">
      {{ restarting ? 'Restarting…' : 'Restart the engine' }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { mdiAlertOctagonOutline } from '@mdi/js'
import { useEngineStore } from '@/stores/engine'

const engine = useEngineStore()
const restarting = ref(false)
async function restart() {
  restarting.value = true
  await engine.restart()
  restarting.value = false
}
</script>

<style scoped>
.problem { margin: auto; max-width: 620px; padding: 32px 24px; display: flex; flex-direction: column; align-items: center; gap: 12px; text-align: center; }
.icon { color: var(--error-color); }
.lead { color: var(--text-secondary); }
.log { width: 100%; text-align: left; border: 1px solid var(--border-color); border-radius: var(--radius-md); background: var(--bg-secondary); }
.log summary { cursor: pointer; padding: 8px 12px; font-size: 12px; color: var(--text-secondary); }
.log pre { padding: 4px 12px 12px; font-size: 12px; max-height: 220px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; }
.btn-primary { margin-top: 6px; padding: 9px 22px; }
</style>
