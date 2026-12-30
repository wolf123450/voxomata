<template>
  <section class="session" :aria-label="`Session ${s.shownAgent?.name ?? ''}`">
    <header class="head">
      <button type="button" class="icon-btn btn-ghost" aria-label="Back to the conversation" title="Back to the conversation (Esc)" @click="s.close()"><AppIcon :path="mdiArrowLeft" :size="18" /></button>
      <div class="names">
        <h2 class="truncate" :title="s.shownAgent?.name">{{ s.shownAgent?.name ?? 'Session' }}</h2>
        <span class="hint truncate" :title="s.shownAgent?.folder">{{ s.shownAgent?.project }}</span>
      </div>
      <span class="state" :class="`state--${status}`" role="status">{{ LABEL[status] }}</span>
    </header>
    <div class="tools">
      <div class="find">
        <label class="sr-only" for="session-search">Search what is loaded of this session</label>
        <AppIcon :path="mdiMagnify" :size="15" class="find-icon" />
        <input id="session-search" v-model="s.query" type="search" placeholder="Search this session" autocomplete="off" @keydown.esc.stop="s.query = ''" />
      </div>
      <label class="toggle"><input v-model="s.steps" type="checkbox" /> Show steps</label>
    </div>

    <div v-if="s.problem" class="problem" role="alert">
      <span>{{ s.problem }}</span>
      <button type="button" @click="s.request()">Try again</button>
    </div>
    <div v-if="s.loading && !s.items.length" class="empty"><span class="spinner" aria-hidden="true"></span><p>Opening session…</p></div>
    <div v-else-if="!s.items.length && !s.more" class="empty"><p v-if="!s.problem">Nothing here yet. It shows up as soon as the session writes something.</p></div>
    <div v-else class="wrap">
      <div ref="scroller" class="transcript" role="log" aria-live="off" aria-label="What the session says and does" tabindex="0" @scroll.passive="onScroll">
        <div class="inner">
          <button v-if="s.more" type="button" class="older" :disabled="s.loadingOlder" @click="loadOlder">{{ s.loadingOlder ? 'Loading…' : 'Load earlier' }}</button>
          <p v-else class="hint start">Start of the session</p>
          <p v-if="!s.shown.length" class="none">{{ s.query.trim() ? `Nothing loaded matches "${s.query}".` : 'Only steps so far.' }}</p>
          <SessionItem v-for="i in s.shown" :key="i.id" :item="i" :active="active" @copy="copy(i.id)" />
          <p v-if="status === 'busy'" class="working"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> Working</p>
        </div>
      </div>
      <button v-if="!stick" type="button" class="jump" @click="jump"><AppIcon :path="mdiArrowDown" :size="14" /> Jump to latest</button>
    </div>

    <p v-if="status === 'blocked'" class="waiting" role="status">
      <AppIcon :path="mdiHandBackRight" :size="14" />
      {{ s.startedHere ? 'It is waiting for you. Your answer below goes straight to it.' : 'It is waiting for you. Answer its question or permission prompt where that session runs. A message from here does not answer it.' }}
    </p>
    <p v-if="sendProblem" class="problem" role="alert">{{ sendProblem }}</p>
    <form class="composer" @submit.prevent="s.send()">
      <label class="sr-only" for="session-input">Message to this session</label>
      <textarea id="session-input" ref="box" v-model="draft" rows="1" :disabled="!usable" :placeholder="placeholder" title="Enter sends, Shift+Enter adds a line" @keydown.enter.exact="onEnter"></textarea>
      <button type="submit" class="btn-primary send" :disabled="!usable || !draft.trim()" :aria-label="sending ? 'Sending' : 'Send to this session'">
        <span v-if="sending" class="spinner spinner--small" aria-hidden="true"></span><AppIcon v-else :path="mdiSend" :size="16" />
      </button>
    </form>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { mdiArrowDown, mdiArrowLeft, mdiHandBackRight, mdiMagnify, mdiSend } from '@mdi/js'
import type { AgentStatus } from '@/types'
import { useSessionStore } from '@/stores/session'
import { useTranscript } from '@/utils/transcript'
import SessionItem from './SessionItem.vue'

const s = useSessionStore()
const tr = useTranscript()
const LABEL: Record<AgentStatus | 'gone', string> = { busy: 'Working', idle: 'Idle', blocked: 'Needs you', done: 'Finished', failed: 'Stopped', unknown: 'Open', gone: 'Not running' }
const status = computed(() => s.agent?.status ?? 'gone')
const active = computed(() => ['busy', 'blocked', 'unknown'].includes(status.value))

const draft = computed({ get: () => (s.id && s.drafts[s.id]) || '', set: (v) => { if (s.id) s.drafts[s.id] = v } })
const sending = computed(() => !!s.id && !!s.sending[s.id])
const sendProblem = computed(() => (s.id ? s.sendProblem[s.id] : null))
const usable = computed(() => s.canSend && !!s.agent && !sending.value)
const placeholder = computed(() => !s.canSend ? 'Sending messages is turned off in the settings' : !s.agent ? 'This session is not running'
  : status.value === 'blocked' && s.startedHere ? 'Answer this session' : 'Message this session')
function onEnter(e: KeyboardEvent) {
  if (e.isComposing) return // the key only accepts what an input method suggests
  e.preventDefault()
  s.send()
}
const box = ref<HTMLTextAreaElement | null>(null)
watch(draft, () => nextTick(() => {
  if (!box.value) return
  box.value.style.height = 'auto'
  box.value.style.height = Math.min(box.value.scrollHeight, 160) + 'px'
}), { immediate: true })

function copy(id: string) {
  const m = s.messages.find((x) => x.id === id)
  if (m) tr.copyMessage(m)
}

// Stay at the newest line until the user scrolls up.
const scroller = ref<HTMLElement | null>(null)
const stick = ref(true)
function toBottom() {
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}
function onScroll() {
  const el = scroller.value
  if (el) stick.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}
function jump() {
  stick.value = true
  toBottom()
}
let fromEnd: number | null = null // where the user was, while earlier items are added above
function loadOlder() {
  const el = scroller.value
  fromEnd = el ? el.scrollHeight - el.scrollTop : null
  stick.value = false
  s.older()
}
watch(() => s.loadingOlder, async (busy) => {
  if (busy || fromEnd === null) return
  const keep = fromEnd
  fromEnd = null
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight - keep
})
watch(() => [s.shown, status.value], async () => {
  if (!stick.value) return
  await nextTick()
  toBottom()
})
watch(() => s.id, () => { stick.value = true; fromEnd = null })
onMounted(toBottom)
</script>

<style scoped>
.session { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.head { display: flex; align-items: center; gap: 10px; padding: 8px 20px 4px 12px; }
.names { flex: 1; min-width: 0; display: flex; flex-direction: column; }
h2 { font-size: 15px; }
.state { flex-shrink: 0; padding: 2px 11px; border-radius: 12px; font-size: 12px; font-weight: 600; background: var(--bg-tertiary); color: var(--text-secondary); }
.state--busy { background: var(--accent-soft); color: var(--accent-color); }
.state--blocked { background: var(--warning-soft); color: var(--warning-color); }
.state--done { color: var(--success-color); }
.state--failed { background: var(--error-soft); color: var(--error-color); }
.tools { display: flex; align-items: center; gap: 14px; padding: 4px 20px 10px; border-bottom: 1px solid var(--border-color); }
.find { position: relative; flex: 1; max-width: 340px; }
.find input { width: 100%; padding-left: 30px; }
.find-icon { position: absolute; left: 9px; top: 9px; color: var(--text-tertiary); pointer-events: none; }
.toggle { display: inline-flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--text-secondary); cursor: pointer; white-space: nowrap; }
.toggle input { accent-color: var(--accent-color); }

.wrap { position: relative; flex: 1; min-height: 0; display: flex; }
.transcript { flex: 1; min-width: 0; overflow-y: auto; padding: 12px 20px; }
.transcript:focus-visible { outline-offset: -2px; }
.inner { display: flex; flex-direction: column; gap: 3px; max-width: 900px; margin: 0 auto; }
.older { align-self: center; margin-bottom: 8px; }
.start { text-align: center; margin-bottom: 8px; }
.none { padding: 24px; text-align: center; color: var(--text-secondary); }
.working { display: flex; align-items: center; gap: 8px; padding: 6px 8px; font-size: 12.5px; color: var(--text-secondary); }
.dots { display: inline-flex; gap: 4px; }
.dots i { width: 5px; height: 5px; border-radius: 50%; background: var(--accent-color); animation: pulse 1.2s ease-in-out infinite; }
.dots i:nth-child(2) { animation-delay: 0.15s; }
.dots i:nth-child(3) { animation-delay: 0.3s; }
@keyframes pulse { 40% { opacity: 0.3; } }
.jump { position: absolute; left: 50%; bottom: 14px; transform: translateX(-50%); display: inline-flex; align-items: center; gap: 6px; padding: 6px 14px; border-radius: 20px; background: var(--bg-elevated); border-color: var(--border-strong); box-shadow: var(--shadow-md); font-size: 12px; }

.empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; padding: 24px; text-align: center; color: var(--text-secondary); }
.spinner { width: 24px; height: 24px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
.spinner--small { width: 16px; height: 16px; border-width: 2px; }
.problem, .waiting { display: flex; align-items: center; gap: 10px; margin: 8px 20px 0; padding: 8px 12px; border-radius: var(--radius-md); font-size: 12.5px; }
.problem { background: var(--error-soft); color: var(--error-color); }
.problem span { flex: 1; }
.waiting { background: var(--warning-soft); color: var(--warning-color); }
.composer { display: flex; align-items: flex-end; gap: 8px; padding: 10px 20px 14px; max-width: 940px; width: 100%; margin: 0 auto; }
textarea { flex: 1; resize: none; max-height: 160px; padding: 10px 14px; border-radius: 20px; line-height: 1.4; font-size: 14px; }
textarea:disabled { opacity: 0.6; cursor: not-allowed; }
.send { width: 40px; height: 40px; padding: 0; border-radius: 50%; display: grid; place-items: center; flex-shrink: 0; }
</style>
