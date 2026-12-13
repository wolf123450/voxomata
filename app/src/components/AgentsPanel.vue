<template>
  <aside class="panel" aria-label="Agents and updates">
    <div class="head">
      <SegmentedControl id="side" v-model="ui.sideTab" label="Agents or updates" :options="tabs" />
      <button v-if="ui.sideTab === 'agents'" type="button" class="icon-btn btn-ghost" aria-label="Refresh agents" title="Refresh" @click="agents.refresh()">
        <AppIcon :path="mdiRefresh" :size="16" />
      </button>
    </div>
    <div id="side-panel" class="body" role="tabpanel" :aria-labelledby="`side-tab-${ui.sideTab}`">
      <AgentsList v-if="ui.sideTab === 'agents'" :now="now" />
      <UpdatesList v-else :now="now" />
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { mdiRefresh } from '@mdi/js'
import { useAgentsStore } from '@/stores/agents'
import { useUpdatesStore } from '@/stores/updates'
import { useUIStore } from '@/stores/ui'
import SegmentedControl, { type Segment } from './SegmentedControl.vue'
import AgentsList from './AgentsList.vue'
import UpdatesList from './UpdatesList.vue'

const agents = useAgentsStore()
const updates = useUpdatesStore()
const ui = useUIStore()

const tabs = computed<Segment[]>(() => [
  { value: 'agents', label: 'Agents', badge: agents.blockedCount, badgeLabel: 'blocked', tone: 'warning' },
  { value: 'updates', label: 'Updates', badge: updates.unseen, badgeLabel: 'new', tone: 'accent' },
])
watch(() => [ui.sideTab, updates.items], () => { if (ui.sideTab === 'updates' && updates.received) updates.markSeen() }, { immediate: true })

// "5 min ago" must keep moving without new events.
const now = ref(Date.now())
let t: ReturnType<typeof setInterval>
onMounted(() => { t = setInterval(() => (now.value = Date.now()), 20_000) })
onBeforeUnmount(() => clearInterval(t))
</script>

<style scoped>
.panel { width: var(--right-panel-width); flex-shrink: 0; display: flex; flex-direction: column; background: var(--bg-secondary); border-left: 1px solid var(--border-color); min-height: 0; }
.head { display: flex; align-items: center; gap: 6px; padding: 10px 12px; }
.body { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; }
.body :deep(.none) { padding: 20px 16px; text-align: center; color: var(--text-secondary); font-size: 13px; display: flex; flex-direction: column; align-items: center; gap: 6px; }
.body :deep(.spinner) { width: 20px; height: 20px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
.body :deep(.search) { position: relative; padding: 0 12px 8px; flex-shrink: 0; }
.body :deep(.search input) { width: 100%; padding-left: 30px; }
.body :deep(.search-icon) { position: absolute; left: 21px; top: 9px; color: var(--text-tertiary); pointer-events: none; }
</style>
