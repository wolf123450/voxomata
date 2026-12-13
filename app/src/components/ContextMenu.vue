<template>
  <Teleport to="body">
    <div
      v-if="ui.menu"
      ref="menuEl"
      class="context-menu"
      :style="{ left: posX + 'px', top: posY + 'px' }"
      role="menu"
      tabindex="-1"
      @click.stop
    >
      <template v-for="(item, i) in ui.menu.items" :key="i">
        <hr v-if="item.type === 'separator'" class="context-menu-sep" />
        <div v-else-if="item.type === 'disabled'" class="context-menu-item context-menu-item--disabled" role="presentation">{{ item.label }}</div>
        <button
          v-else
          class="context-menu-item"
          :class="{ 'context-menu-item--danger': item.danger }"
          role="menuitem"
          @click="run(item)"
        >
          <span class="item-label">{{ item.label }}</span>
          <span v-if="item.shortcut" class="item-shortcut">{{ item.shortcut }}</span>
        </button>
      </template>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useUIStore } from '@/stores/ui'
import type { MenuItem } from '@/stores/ui'

const ui = useUIStore()
const menuEl = ref<HTMLElement | null>(null)
const posX = ref(0)
const posY = ref(0)

watch(() => ui.menu, async (m) => {
  if (!m) return
  posX.value = m.x
  posY.value = m.y
  await nextTick()
  if (!menuEl.value) return
  const rect = menuEl.value.getBoundingClientRect()
  if (rect.right > window.innerWidth) posX.value -= rect.right - window.innerWidth + 4
  if (rect.bottom > window.innerHeight) posY.value -= rect.bottom - window.innerHeight + 4
  menuEl.value.focus()
})

function run(item: Extract<MenuItem, { type: 'action' }>) {
  ui.hideContextMenu()
  item.callback()
}
function onKeydown(e: KeyboardEvent) {
  if (ui.menu && e.key === 'Escape') { e.stopPropagation(); ui.hideContextMenu() }
}
function onPointerdown(e: PointerEvent) {
  if (ui.menu && !menuEl.value?.contains(e.target as Node)) ui.hideContextMenu()
}
onMounted(() => {
  document.addEventListener('pointerdown', onPointerdown, { capture: true })
  document.addEventListener('keydown', onKeydown, { capture: true })
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onPointerdown, { capture: true })
  document.removeEventListener('keydown', onKeydown, { capture: true })
})
</script>

<style scoped>
.context-menu {
  position: fixed; z-index: 3000; min-width: 180px; padding: 4px 0; outline: none;
  background: var(--bg-elevated); border: 1px solid var(--border-color);
  border-radius: var(--radius-md); box-shadow: var(--shadow-lg);
}
.context-menu-item {
  display: flex; align-items: center; justify-content: space-between; gap: 24px; width: 100%;
  padding: 6px 14px; background: none; border: none; border-radius: 0; text-align: left;
  font-size: 13px; color: var(--text-primary); cursor: pointer; white-space: nowrap;
}
.context-menu-item:hover { background: var(--accent-color); color: var(--accent-contrast); }
.context-menu-item--disabled { color: var(--text-tertiary); cursor: default; font-size: 11px; letter-spacing: 0.04em; text-transform: uppercase; padding: 6px 14px 2px; }
.context-menu-item--disabled:hover { background: none; color: var(--text-tertiary); }
.context-menu-item--danger { color: var(--error-color); }
.context-menu-item--danger:hover { background: var(--error-color); color: #fff; }
.item-shortcut { font-size: 11px; opacity: 0.65; }
.context-menu-sep { margin: 4px 0; border: none; border-top: 1px solid var(--border-color); }
</style>
