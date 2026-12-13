<template>
  <transition name="modal-fade">
    <div v-if="ui.helpOpen" class="scrim" @mousedown.self="close">
      <div ref="dialog" class="dialog" role="dialog" aria-modal="true" aria-labelledby="help-title" tabindex="-1" @keydown.esc.stop="close">
        <header>
          <h2 id="help-title">Keyboard shortcuts</h2>
          <button type="button" class="icon-btn btn-ghost" aria-label="Close" @click="close"><AppIcon :path="mdiClose" :size="16" /></button>
        </header>
        <dl>
          <template v-for="s in SHORTCUTS" :key="s.keys">
            <dt>{{ s.label }}</dt>
            <dd><kbd v-for="k in s.keys.split('+')" :key="k">{{ k }}</kbd></dd>
          </template>
        </dl>
        <p class="hint">Enter in the message box sends. It never approves an agent: use the Approve button.</p>
      </div>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { mdiClose } from '@mdi/js'
import { useUIStore } from '@/stores/ui'
import { useFocusTrap } from '@/utils/useFocusTrap'
import { SHORTCUTS } from '@/utils/shortcuts'

const ui = useUIStore()
const dialog = ref<HTMLElement | null>(null)
useFocusTrap(dialog, computed(() => ui.helpOpen))
function close() { ui.helpOpen = false }
</script>

<style scoped>
.scrim { position: fixed; inset: 0; z-index: 2500; background: rgba(0, 0, 0, 0.5); display: grid; place-items: center; padding: 16px; }
.dialog { width: min(460px, 100%); max-height: 100%; overflow: auto; background: var(--bg-elevated); border: 1px solid var(--border-color); border-radius: var(--radius-lg); box-shadow: var(--shadow-lg); padding: 18px 22px 16px; outline: none; }
header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
h2 { margin: 0; }
dl { display: grid; grid-template-columns: 1fr auto; gap: 9px 18px; align-items: center; margin: 10px 0 14px; }
dt { font-size: 13.5px; }
dd { display: flex; gap: 4px; justify-content: flex-end; flex-wrap: wrap; }
</style>
