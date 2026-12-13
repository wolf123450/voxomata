<template>
  <aside class="panel" aria-label="Agents">
    <div class="head">
      <h2>Agents</h2>
      <button type="button" class="icon-btn btn-ghost" aria-label="Refresh agents" title="Refresh" @click="agents.refresh()">
        <AppIcon :path="mdiRefresh" :size="16" />
      </button>
    </div>
    <p v-if="agents.error" class="error" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="14" /> {{ agents.error }}</p>

    <div v-if="!agents.received" class="none"><span class="spinner" aria-hidden="true"></span> Looking for agents…</div>
    <div v-else-if="!agents.items.length" class="none">
      <p>No agents are running.</p>
      <p class="hint">Ask Claude to start one and it will show up here.</p>
    </div>
    <div v-else class="groups">
      <section v-for="g in agents.groups" :key="g.status" class="group" :aria-label="`${LABEL[g.status]} agents`">
        <h3 class="group-title" :class="`group-title--${g.status}`">
          {{ LABEL[g.status] }} <span class="count">{{ g.agents.length }}</span>
        </h3>
        <ul>
          <li v-for="a in g.agents" :key="a.id" class="agent" :class="`agent--${a.status}`">
            <div class="row1">
              <span class="project truncate">{{ a.project }}</span>
              <span v-if="a.status === 'blocked'" class="flag"><AppIcon :path="mdiHandBackRight" :size="12" /> Needs you</span>
            </div>
            <div class="name">{{ a.name }}</div>
            <div class="row3">
              <span>{{ a.kind === 'background' ? 'Background' : 'Interactive' }}</span>
              <span aria-hidden="true">·</span>
              <span>started {{ ago(a.started_at, now) }}</span>
            </div>
          </li>
        </ul>
      </section>
    </div>
    <section v-if="agents.events.length" class="updates" aria-label="Updates">
      <h3 class="group-title">Updates <span class="count">{{ agents.events.length }}</span></h3>
      <ul>
        <li v-for="e in shown" :key="e.id"><EventItem :event="e" :when="ago(e.time, now)" /></li>
      </ul>
      <button v-if="agents.events.length > SHORT" type="button" class="all btn-ghost" :aria-expanded="all" @click="all = !all">{{ all ? 'Show fewer' : `Show all ${agents.events.length}` }}</button>
    </section>
    <p v-if="agents.updatedAt" class="foot hint">Updated {{ ago(agents.updatedAt, now) }}</p>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from 'vue'
import { mdiRefresh, mdiAlertCircleOutline, mdiHandBackRight } from '@mdi/js'
import type { AgentStatus } from '@/types'
import { useAgentsStore } from '@/stores/agents'
import { ago } from '@/utils/format'
import EventItem from './EventItem.vue'

const agents = useAgentsStore()
const SHORT = 6
const all = ref(false)
const shown = computed(() => (all.value ? agents.events : agents.events.slice(0, SHORT)))
const LABEL: Record<AgentStatus, string> = { blocked: 'Blocked', busy: 'Busy', done: 'Finished', failed: 'Stopped', idle: 'Idle', unknown: 'Unknown' }

// "5 min ago" must keep moving without new events.
const now = ref(Date.now())
let t: ReturnType<typeof setInterval>
onMounted(() => { t = setInterval(() => (now.value = Date.now()), 20_000) })
onBeforeUnmount(() => clearInterval(t))
</script>

<style scoped>
.panel { width: var(--right-panel-width); flex-shrink: 0; display: flex; flex-direction: column; background: var(--bg-secondary); border-left: 1px solid var(--border-color); min-height: 0; overflow-y: auto; }
.head { display: flex; align-items: center; justify-content: space-between; padding: 12px 12px 6px 16px; }
.head h2 { font-size: 15px; margin: 0; }
.error { margin: 0 12px 8px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--error-soft); color: var(--error-color); font-size: 12px; display: flex; gap: 6px; align-items: flex-start; }
.none { padding: 20px 16px; text-align: center; color: var(--text-secondary); font-size: 13px; display: flex; flex-direction: column; align-items: center; gap: 6px; }
.spinner { width: 20px; height: 20px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }

.groups { padding: 0 10px 10px; display: flex; flex-direction: column; gap: 14px; }
.group-title { display: flex; align-items: center; gap: 8px; margin: 4px 6px 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-tertiary); }
.group-title--blocked { color: var(--warning-color); }
.count { font-weight: 600; padding: 0 7px; border-radius: 10px; background: var(--bg-tertiary); color: var(--text-secondary); letter-spacing: 0; }
.group-title--blocked .count { background: var(--warning-soft); color: var(--warning-color); }
ul { list-style: none; display: flex; flex-direction: column; gap: 6px; }

.agent { padding: 9px 11px; border-radius: var(--radius-md); background: var(--bg-card); border: 1px solid var(--border-color); border-left: 3px solid var(--border-strong); }
.agent--busy { border-left-color: var(--accent-color); }
.agent--done { border-left-color: var(--success-color); }
.agent--failed { border-left-color: var(--error-color); }
.agent--idle { opacity: 0.85; }
.agent--blocked { background: var(--warning-soft); border-color: var(--warning-color); border-left-width: 4px; box-shadow: 0 0 0 1px var(--warning-soft); }
.row1 { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.project { font-size: 12px; font-weight: 700; color: var(--text-secondary); }
.flag { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 700; color: var(--warning-color); white-space: nowrap; }
.name { font-size: 13.5px; margin: 1px 0 3px; overflow-wrap: anywhere; }
.row3 { display: flex; gap: 6px; font-size: 11.5px; color: var(--text-tertiary); }
.updates { padding: 4px 10px 10px; }
.all { margin: 6px; font-size: 12px; color: var(--accent-color); }
.foot { padding: 4px 16px 12px; margin-top: auto; }
</style>
