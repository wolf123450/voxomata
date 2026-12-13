<template>
  <div v-if="!updates.received" class="none"><span class="spinner" aria-hidden="true"></span> Loading updates…</div>
  <div v-else-if="!updates.items.length" class="none">
    <p>No updates.</p>
    <p class="hint">Questions, replies and results from your agents show up here, and what the app did for you.</p>
  </div>
  <template v-else>
    <div class="search">
      <label class="sr-only" for="update-search">Search updates</label>
      <AppIcon :path="mdiMagnify" :size="15" class="search-icon" />
      <input id="update-search" v-model="updates.query" type="search" placeholder="Search updates" autocomplete="off" />
    </div>
    <div class="tools">
      <label class="sr-only" for="update-kind">Show</label>
      <select id="update-kind" v-model="updates.kind">
        <option v-for="k in KINDS" :key="k.value" :value="k.value">{{ k.label }}</option>
      </select>
      <button type="button" class="icon-btn btn-ghost" :aria-label="order" :title="order" @click="updates.oldestFirst = !updates.oldestFirst">
        <AppIcon :path="updates.oldestFirst ? mdiSortClockAscendingOutline : mdiSortClockDescendingOutline" :size="16" />
      </button>
      <button v-if="updates.shown.length && !confirming" type="button" class="clear btn-ghost" @click="ask">
        {{ updates.filtered ? `Clear shown (${updates.shown.length})` : 'Clear all' }}
      </button>
    </div>
    <div v-if="confirming" class="confirm" role="alertdialog" aria-label="Clear updates?" @keydown.esc.stop="confirming = null">
      <span>Clear {{ confirming.length === 1 ? '1 update' : `${confirming.length} updates` }}?</span>
      <button type="button" class="btn-danger" @click="clear">Clear</button>
      <button ref="keep" type="button" @click="confirming = null">Keep</button>
    </div>
    <ul v-if="updates.shown.length">
      <li v-for="e in updates.shown" :key="e.id">
        <EventItem :event="e" :when="ago(e.time, now)" removable @remove="updates.clear([e.id])" />
      </li>
    </ul>
    <div v-else class="none">
      <p>No update matches.</p>
      <button type="button" @click="updates.showAll()">Show everything</button>
    </div>
  </template>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { mdiMagnify, mdiSortClockAscendingOutline, mdiSortClockDescendingOutline } from '@mdi/js'
import { KINDS, useUpdatesStore } from '@/stores/updates'
import { ago } from '@/utils/format'
import EventItem from './EventItem.vue'

defineProps<{ now: number }>()
const updates = useUpdatesStore()
const order = computed(() => (updates.oldestFirst ? 'Oldest first. Show newest first' : 'Newest first. Show oldest first'))

// The ids are fixed when asked, so an update that arrives meanwhile is not cleared unseen.
const confirming = ref<string[] | null>(null)
const keep = ref<HTMLButtonElement>()
function ask() {
  confirming.value = updates.shown.map((e) => e.id)
  nextTick(() => keep.value?.focus())
}
function clear() {
  if (confirming.value) updates.clear(confirming.value)
  confirming.value = null
}
</script>

<style scoped>
.tools { display: flex; align-items: center; gap: 6px; padding: 0 12px 8px; }
.tools select { flex: 1; min-width: 0; }
.clear { font-size: 12px; padding: 6px 8px; color: var(--accent-color); white-space: nowrap; }
.confirm { display: flex; align-items: center; gap: 6px; margin: 0 12px 8px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--bg-tertiary); font-size: 12.5px; }
.confirm span { flex: 1; }
.confirm button { padding: 4px 10px; }
ul { list-style: none; display: flex; flex-direction: column; gap: 6px; padding: 0 10px 12px; }
</style>
