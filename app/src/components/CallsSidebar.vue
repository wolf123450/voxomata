<template>
  <aside class="sidebar" aria-label="Calls">
    <div class="head">
      <h2>Calls</h2>
    </div>

    <button
      type="button"
      class="live"
      :class="{ active: !calls.isViewingOld && !session.id && ui.view === 'main' }"
      :aria-current="!calls.isViewingOld && !session.id ? 'page' : undefined"
      @click="goLive"
    >
      <span class="dot" :class="`dot--${engine.state}`" aria-hidden="true"></span>
      <span class="live-text">
        <strong>{{ engine.inCall ? 'Live call' : 'Current view' }}</strong>
        <span class="hint">{{ engine.inCall ? STATE[engine.state] : 'Not in a call' }}</span>
      </span>
    </button>

    <div class="search">
      <label class="sr-only" for="call-search">Search past calls by title</label>
      <AppIcon :path="mdiMagnify" :size="15" class="search-icon" />
      <input id="call-search" v-model="calls.query" type="search" placeholder="Search past calls" autocomplete="off" />
    </div>

    <div class="sec-label list-label">Past calls</div>
    <ul v-if="calls.filtered.length" class="list">
      <li v-for="c in calls.filtered" :key="c.id" class="item" :class="{ active: calls.viewingId === c.id && !session.id }" :data-call-id="c.id">
        <template v-if="confirming === c.id">
          <div class="confirm" role="alertdialog" :aria-label="`Delete ${c.title || 'this call'}?`">
            <span>Delete this call for good?</span>
            <div class="confirm-btns">
              <button type="button" class="btn-danger" @click="doDelete(c.id)">Delete</button>
              <button type="button" ref="cancelBtn" @click="confirming = null">Keep</button>
            </div>
          </div>
        </template>
        <template v-else>
          <button type="button" class="open" :aria-current="calls.viewingId === c.id ? 'true' : undefined" @click="open(c.id)">
            <span class="title truncate">{{ c.title || 'Untitled call' }}</span>
            <span class="meta">{{ formatShort(c.started_at) }} · {{ c.message_count }} msg</span>
          </button>
          <span class="actions">
            <button type="button" class="icon-btn btn-ghost" :aria-label="`Copy ${c.title || 'call'}`" title="Copy as text" @click="copyCall(c.id)"><AppIcon :path="mdiContentCopy" :size="14" /></button>
            <button type="button" class="icon-btn btn-ghost" :aria-label="`Delete ${c.title || 'call'}`" title="Delete" @click="ask(c.id)"><AppIcon :path="mdiTrashCanOutline" :size="15" /></button>
          </span>
        </template>
      </li>
    </ul>
    <p v-else-if="calls.items.length" class="none">No call matches "{{ calls.query }}".</p>
    <p v-else class="none">No past calls yet. They show up here after your first call.</p>
  </aside>
</template>

<script setup lang="ts">
import { ref, nextTick } from 'vue'
import { mdiMagnify, mdiContentCopy, mdiTrashCanOutline } from '@mdi/js'
import type { EngineState } from '@/types'
import { useCallsStore } from '@/stores/calls'
import { useEngineStore } from '@/stores/engine'
import { useUIStore } from '@/stores/ui'
import { useSessionStore } from '@/stores/session'
import { formatShort, messagesToText } from '@/utils/format'
import { copyText } from '@/utils/clipboard'

const calls = useCallsStore()
const engine = useEngineStore()
const ui = useUIStore()
const session = useSessionStore()
const confirming = ref<string | null>(null)
const cancelBtn = ref<HTMLButtonElement[] | HTMLButtonElement | null>(null)

const STATE: Record<EngineState, string> = {
  loading: 'Loading', off: 'Off', listening: 'Listening', hearing: 'Hearing you', thinking: 'Thinking', speaking: 'Speaking',
}

function goLive() {
  session.close()
  calls.backToLive()
  ui.showSettings(false)
}
function open(id: string) {
  ui.showSettings(false)
  calls.open(id)
}
async function ask(id: string) {
  confirming.value = id
  await nextTick()
  const b = Array.isArray(cancelBtn.value) ? cancelBtn.value[0] : cancelBtn.value
  b?.focus()
}
function doDelete(id: string) {
  confirming.value = null
  calls.remove(id)
  ui.notify('Call deleted', 'info', 2000)
}

/** Copy a past call as text: fetch it if it is not the one on screen. */
async function copyCall(id: string) {
  const summary = calls.items.find((c) => c.id === id)
  if (calls.viewing?.id === id) {
    const ok = await copyText(messagesToText(calls.viewing.messages, { title: summary?.title, startedAt: summary?.started_at }))
    ui.notify(ok ? 'Call copied' : 'Could not copy', ok ? 'success' : 'error', 2000)
    return
  }
  ui.notify('Open the call first, then copy it.', 'info')
  open(id)
}
</script>

<style scoped>
.sidebar { width: var(--sidebar-width); flex-shrink: 0; display: flex; flex-direction: column; background: var(--bg-secondary); border-right: 1px solid var(--border-color); min-height: 0; }
.head { padding: 14px 16px 8px; }
.head h2 { font-size: 15px; }

.live { display: flex; align-items: center; gap: 10px; margin: 0 10px; padding: 9px 12px; text-align: left; border-radius: var(--radius-md); background: var(--bg-card); }
.live.active { border-color: var(--accent-color); background: var(--accent-soft); }
.live-text { display: flex; flex-direction: column; line-height: 1.25; min-width: 0; }
.dot { width: 10px; height: 10px; border-radius: 50%; background: var(--text-tertiary); flex-shrink: 0; }
.dot--listening { background: var(--accent-color); }
.dot--hearing { background: var(--success-color); }
.dot--thinking { background: var(--warning-color); }
.dot--speaking { background: #b392ff; }

.search { position: relative; margin: 10px 10px 4px; }
.search input { width: 100%; padding-left: 30px; }
.search-icon { position: absolute; left: 10px; top: 50%; transform: translateY(-50%); color: var(--text-tertiary); pointer-events: none; }
.list-label { padding: 10px 16px 4px; }

.list { list-style: none; overflow-y: auto; padding: 0 6px 12px; flex: 1; min-height: 0; }
.item { position: relative; display: flex; align-items: stretch; border-radius: var(--radius-md); margin-bottom: 2px; }
.item:hover { background: var(--bg-card-hover); }
.item.active { background: var(--accent-soft); }
.open { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; padding: 8px 10px; text-align: left; background: none; border: none; border-radius: var(--radius-md); }
.open:hover:not(:disabled) { background: none; }
.title { font-size: 13px; font-weight: 500; }
.meta { font-size: 11.5px; color: var(--text-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.actions { display: flex; align-items: center; opacity: 0; padding-right: 4px; transition: opacity var(--transition-fast); }
.item:hover .actions, .item:focus-within .actions { opacity: 1; }
.confirm { flex: 1; padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; }
.confirm-btns { display: flex; gap: 8px; }
.confirm-btns button { padding: 4px 12px; font-size: 12px; }
.none { padding: 12px 16px; font-size: 12.5px; color: var(--text-tertiary); }
</style>
