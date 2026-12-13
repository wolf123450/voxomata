<template>
  <section v-if="p" class="proposal" :class="`proposal--${p.state}`" aria-labelledby="proposal-title" role="region">
    <header class="head">
      <AppIcon :path="mdiRobotOutline" :size="20" class="head-icon" />
      <div class="head-text">
        <h2 id="proposal-title">
          <template v-if="msg && p.state === 'pending'">Send this message to {{ p.target }}?</template>
          <template v-else-if="msg && p.state === 'starting'">Sending the message</template>
          <template v-else-if="msg && p.state === 'started'">Message sent to {{ p.target }}</template>
          <template v-else-if="msg">The message had a problem</template>
          <template v-else-if="p.state === 'pending'">Claude wants to start an agent</template>
          <template v-else-if="p.state === 'starting'">Starting the agent</template>
          <template v-else-if="p.state === 'started'">Agent started</template>
          <template v-else>The agent did not start</template>
        </h2>
        <p class="where"><strong>{{ p.project }}</strong> <code class="folder">{{ p.folder }}</code></p>
      </div>
      <span v-if="!msg" class="badge" :class="p.can_edit ? 'badge--edit' : 'badge--read'">
        <AppIcon :path="p.can_edit ? mdiPencilOutline : mdiEyeOutline" :size="13" />
        {{ p.can_edit ? 'Can make changes' : 'Read-only' }}
      </span>
    </header>

    <div class="body">
      <div class="sec-label">{{ msg ? 'Message' : 'Task' }}</div>
      <p class="task" tabindex="0" :aria-label="msg ? 'Full message text' : 'Full task text'">{{ p.task }}</p>
      <div v-if="p.allowed_tools.length" class="tools">
        <span class="sec-label">Allowed tools</span>
        <ul>
          <li v-for="t in p.allowed_tools" :key="t"><code>{{ t }}</code></li>
        </ul>
      </div>
    </div>

    <footer class="foot">
      <template v-if="p.state === 'pending'">
        <span class="hint">{{ msg ? 'Nothing is sent until you approve.' : 'Nothing starts until you approve.' }}</span>
        <button type="button" class="btn-danger" :disabled="busy" @click="proposals.reject(p.id)">Reject</button>
        <button type="button" class="btn-primary" :disabled="busy" @click="proposals.approve(p.id)">
          {{ proposals.answering[p.id] === 'approve' ? 'Sending…' : msg ? 'Approve and send' : 'Approve and start' }}
        </button>
      </template>
      <template v-else-if="p.state === 'starting'">
        <span class="starting"><span class="spinner" aria-hidden="true"></span> {{ msg ? 'Delivering it.' : 'Opening the agent.' }} This can take a few seconds.</span>
      </template>
      <template v-else-if="p.state === 'started'">
        <span class="ok" role="status"><AppIcon :path="mdiCheckCircleOutline" :size="16" /> {{ msg ? 'In its inbox. Ask Claude later what came of it.' : 'Running now. You can follow it in the agents panel.' }}</span>
        <button type="button" @click="proposals.dismiss(p.id)">Dismiss</button>
      </template>
      <template v-else>
        <span class="fail" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="16" /> {{ p.error || 'Unknown error.' }}</span>
        <button type="button" @click="proposals.dismiss(p.id)">Dismiss</button>
      </template>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { mdiRobotOutline, mdiPencilOutline, mdiEyeOutline, mdiCheckCircleOutline, mdiAlertCircleOutline } from '@mdi/js'
import { useProposalsStore } from '@/stores/proposals'

const proposals = useProposalsStore()
const p = computed(() => proposals.current)
const msg = computed(() => p.value?.kind === 'message')
const busy = computed(() => !!(p.value && proposals.answering[p.value.id]))
</script>

<style scoped>
.proposal {
  margin: 10px 20px 0; border: 1px solid var(--border-strong); border-left: 4px solid var(--accent-color);
  border-radius: var(--radius-lg); background: var(--bg-elevated); box-shadow: var(--shadow-md);
  display: flex; flex-direction: column; max-height: 46%; min-height: 0; flex-shrink: 1; overflow: hidden;
  animation: fadeIn 250ms ease-out;
}
.proposal--pending { border-left-color: var(--warning-color); }
.proposal--started { border-left-color: var(--success-color); }
.proposal--failed { border-left-color: var(--error-color); }

.head { display: flex; align-items: flex-start; gap: 12px; padding: 12px 16px 6px; }
.head-icon { color: var(--warning-color); margin-top: 2px; flex-shrink: 0; }
.head-text { flex: 1; min-width: 0; }
h2 { margin: 0; font-size: 15px; }
.where { margin-top: 2px; font-size: 13px; color: var(--text-secondary); overflow-wrap: anywhere; }
.folder { margin-left: 6px; font-size: 11.5px; }
.badge { display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px; border-radius: 20px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.badge--edit { background: var(--warning-soft); color: var(--warning-color); }
.badge--read { background: var(--accent-soft); color: var(--accent-color); }

.body { padding: 4px 16px 8px; overflow-y: auto; min-height: 0; }
.task { margin: 4px 0 8px; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 14px; line-height: 1.55; padding: 10px 12px; border-radius: var(--radius-md); background: var(--bg-secondary); user-select: text; }
.tools { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px; }
.tools ul { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; }

.foot { display: flex; align-items: center; justify-content: flex-end; gap: 10px; padding: 10px 16px 12px; border-top: 1px solid var(--border-color); flex-wrap: wrap; }
.foot .hint, .foot .starting, .foot .ok, .foot .fail { margin-right: auto; }
.starting, .ok, .fail { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; }
.ok { color: var(--success-color); }
.fail { color: var(--error-color); }
.spinner { width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
</style>
