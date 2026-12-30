<template>
  <p v-if="agents.error" class="error" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="14" /> {{ agents.error }}</p>

  <div v-if="!agents.received" class="none"><span class="spinner" aria-hidden="true"></span> Looking for agents…</div>
  <div v-else-if="!agents.items.length" class="none">
    <p>No agents are running.</p>
    <p class="hint">Ask Claude to start one and it will show up here.</p>
  </div>
  <template v-else>
    <div class="search">
      <label class="sr-only" for="agent-search">Search agents by name or project</label>
      <AppIcon :path="mdiMagnify" :size="15" class="search-icon" />
      <input id="agent-search" v-model="agents.query" type="search" placeholder="Search agents" autocomplete="off" />
    </div>
    <p v-if="!agents.groups.length" class="none">No agent matches "{{ agents.query }}".</p>
    <div class="groups">
      <section v-for="g in agents.groups" :key="g.group" :aria-label="`${LABEL[g.group]} agents`">
        <h3 class="group-title" :class="`group-title--${g.group}`">
          {{ LABEL[g.group] }} <span class="count">{{ g.agents.length }}</span>
        </h3>
        <ul>
          <li v-for="a in g.agents" :key="a.id" class="agent" :class="[`agent--${a.status}`, { 'agent--open': session.id === a.id }]">
            <div class="row1">
              <span class="project truncate">{{ a.project }}</span>
              <span v-if="a.status === 'blocked'" class="flag flag--blocked"><AppIcon :path="mdiHandBackRight" :size="12" /> Needs you</span>
              <span v-else-if="a.status === 'done'" class="flag flag--done"><AppIcon :path="mdiCheck" :size="12" /> Finished</span>
            </div>
            <button type="button" class="name" :aria-current="session.id === a.id ? 'true' : undefined" title="Read along with this session" @click="open(a.id)">{{ a.name }}</button>
            <div class="row3">
              <span>{{ a.kind === 'background' ? 'Background' : 'Interactive' }}</span>
              <span aria-hidden="true">·</span>
              <span>started {{ ago(a.started_at, now) }}</span>
            </div>
          </li>
        </ul>
      </section>
    </div>
  </template>
  <p v-if="agents.updatedAt" class="foot hint">Updated {{ ago(agents.updatedAt, now) }}</p>
</template>

<script setup lang="ts">
import { mdiAlertCircleOutline, mdiCheck, mdiHandBackRight, mdiMagnify } from '@mdi/js'
import { useAgentsStore, type AgentGroup } from '@/stores/agents'
import { useSessionStore } from '@/stores/session'
import { useUIStore } from '@/stores/ui'
import { ago } from '@/utils/format'

defineProps<{ now: number }>()
const agents = useAgentsStore()
const session = useSessionStore()
const ui = useUIStore()
function open(id: string) {
  session.open(id)
  if (window.matchMedia?.('(max-width: 820px)').matches) ui.agentsOpen = false // it lies over the session there
}
const LABEL: Record<AgentGroup, string> = { blocked: 'Blocked', busy: 'Busy', stopped: 'Stopped', idle: 'Idle' }
</script>

<style scoped>
.error { margin: 0 12px 8px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--error-soft); color: var(--error-color); font-size: 12px; display: flex; gap: 6px; align-items: flex-start; }
.groups { padding: 0 10px 10px; display: flex; flex-direction: column; gap: 14px; }
.group-title { display: flex; align-items: center; gap: 8px; margin: 4px 6px 6px; font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-tertiary); }
.group-title--blocked { color: var(--warning-color); }
.count { font-weight: 600; padding: 0 7px; border-radius: 10px; background: var(--bg-tertiary); color: var(--text-secondary); letter-spacing: 0; }
.group-title--blocked .count { background: var(--warning-soft); color: var(--warning-color); }
ul { list-style: none; display: flex; flex-direction: column; gap: 6px; }

.agent { position: relative; transition: background-color var(--transition-fast); padding: 9px 11px; border-radius: var(--radius-md); background: var(--bg-card); border: 1px solid var(--border-color); border-left: 3px solid var(--border-strong); }
.agent--busy { border-left-color: var(--accent-color); }
.agent--done { border-left-color: var(--success-color); }
.agent--failed { border-left-color: var(--error-color); }
.agent--idle { opacity: 0.85; }
.agent--blocked { background: var(--warning-soft); border-color: var(--warning-color); border-left-width: 4px; box-shadow: 0 0 0 1px var(--warning-soft); }
.row1 { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.project { font-size: 12px; font-weight: 700; color: var(--text-secondary); }
.flag { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 700; white-space: nowrap; }
.flag--blocked { color: var(--warning-color); }
.flag--done { color: var(--success-color); }
.agent:hover { background: var(--bg-card-hover); }
.agent--open { background: var(--accent-soft); border-color: var(--accent-color); opacity: 1; }
.name { display: block; width: 100%; padding: 0; border: 0; background: none; text-align: left; font-size: 13.5px; font-weight: 400; margin: 1px 0 3px; overflow-wrap: anywhere; }
.name:hover:not(:disabled) { background: none; }
.name::after { content: ''; position: absolute; inset: 0; border-radius: var(--radius-md); }
.name:focus-visible { outline: none; }
.name:focus-visible::after { outline: 2px solid var(--accent-color); outline-offset: 1px; }
.row3 { display: flex; gap: 6px; font-size: 11.5px; color: var(--text-tertiary); }
.foot { padding: 4px 16px 12px; margin-top: auto; }
</style>
