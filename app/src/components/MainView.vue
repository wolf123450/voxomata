<template>
  <section class="main" aria-label="Conversation">
    <EngineProblem v-if="engine.dead" />
    <template v-else>
      <div class="callbar">
        <StateOrb :state="engine.state" :level="engine.level" :size="54" />
        <div class="status">
          <strong class="state-name" role="status" aria-live="polite">{{ STATE_LABEL[engine.state] }}</strong>
          <span class="state-hint">{{ hint }}</span>
          <div v-if="engine.inCall" class="meter" role="meter" aria-label="Microphone level" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="Math.round(engine.level * 100)">
            <span :style="{ width: Math.round(engine.level * 100) + '%' }"></span>
          </div>
        </div>
        <button v-if="engine.state === 'speaking'" type="button" class="stop" title="Stop speaking (Esc)" @click="engine.stopSpeaking()">
          <AppIcon :path="mdiStop" :size="14" /> Stop speaking
        </button>
        <button
          type="button"
          class="callbtn"
          :class="engine.inCall ? 'callbtn--end' : 'callbtn--start'"
          :disabled="engine.state === 'loading'"
          :title="`${engine.inCall ? 'End call' : 'Start call'} (${keys('Ctrl+Shift+Space')})`"
          @click="engine.toggleCall()"
        >
          <AppIcon :path="engine.inCall ? mdiPhoneHangup : mdiMicrophone" :size="18" />
          {{ engine.inCall ? 'End call' : engine.state === 'loading' ? 'Loading…' : 'Start call' }}
        </button>
      </div>

      <SessionView v-if="session.id" />
      <template v-else>
      <div v-if="calls.isViewingOld" class="oldbanner" role="status">
        <AppIcon :path="mdiHistory" :size="16" />
        <span class="old-text">
          Viewing a past call<template v-if="calls.viewingSummary"> from {{ formatDateTime(calls.viewingSummary.started_at) }}</template>.
          <template v-if="engine.inCall">Your live call is still running ({{ STATE_LABEL[engine.state].toLowerCase() }}).</template>
        </span>
        <button type="button" class="btn-primary" @click="calls.backToLive()">
          {{ engine.inCall ? 'Back to live call' : 'Back to live view' }}
        </button>
      </div>

      <div v-if="calls.isViewingOld && calls.loading" class="empty"><span class="spinner" aria-hidden="true"></span><p>Opening call…</p></div>
      <div v-else-if="!engine.greeted && !calls.isViewingOld" class="empty"><span class="spinner" aria-hidden="true"></span><p>Connecting to the engine…</p></div>
      <div v-else-if="engine.state === 'loading' && !calls.isViewingOld" class="empty">
        <span class="spinner" aria-hidden="true"></span>
        <p>Getting ready</p>
        <p class="hint">{{ engine.detail || 'Loading the speech models. The first start takes a little longer.' }}</p>
      </div>
      <template v-else>
        <div v-if="!entries.length" class="empty">
          <template v-if="calls.isViewingOld">
            <AppIcon :path="mdiMessageOutline" :size="30" />
            <p>This call has no messages.</p>
          </template>
          <template v-else-if="engine.inCall">
            <AppIcon :path="mdiMicrophone" :size="30" />
            <p>Go ahead, I'm listening.</p>
            <p class="hint">You can also type below.</p>
          </template>
          <template v-else>
            <AppIcon :path="mdiMessageProcessingOutline" :size="30" />
            <p class="big">Ready when you are</p>
            <p class="hint">Press <strong>Start call</strong> and just talk. Ask about your projects or your running agents.</p>
          </template>
        </div>
        <TranscriptView v-else :entries="entries" :revision="revision" :reset-key="resetKey" @copy="tr.copyMessage" />
      </template>

      <Composer v-if="!calls.isViewingOld" />
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { keys } from '@/utils/platform'
import { computed } from 'vue'
import { mdiMicrophone, mdiPhoneHangup, mdiStop, mdiHistory, mdiMessageOutline, mdiMessageProcessingOutline } from '@mdi/js'
import type { EngineState } from '@/types'
import { useEngineStore } from '@/stores/engine'
import { useCallsStore } from '@/stores/calls'
import { useSessionStore } from '@/stores/session'
import { useConversationStore, type Entry } from '@/stores/conversation'
import { useTranscript } from '@/utils/transcript'
import { formatDateTime } from '@/utils/format'
import StateOrb from './StateOrb.vue'
import TranscriptView from './TranscriptView.vue'
import Composer from './Composer.vue'
import SessionView from './SessionView.vue'
import EngineProblem from './EngineProblem.vue'

const engine = useEngineStore()
const calls = useCallsStore()
const session = useSessionStore()
const conv = useConversationStore()
const tr = useTranscript()

const STATE_LABEL: Record<EngineState, string> = {
  loading: 'Loading', off: 'Not in a call', listening: 'Listening', hearing: 'Hearing you', thinking: 'Thinking', speaking: 'Speaking',
}
const HINTS: Record<EngineState, string> = {
  loading: 'Getting the speech models ready',
  off: 'Start a call to talk to Claude',
  listening: 'Go ahead',
  hearing: 'Take your time',
  thinking: 'Working on a reply',
  speaking: 'Speak to interrupt, or press Stop',
}
const hint = computed(() => engine.detail || HINTS[engine.state])

const entries = computed<Entry[]>(() =>
  calls.isViewingOld
    ? (calls.viewing?.messages ?? []).map((m) => ({ kind: 'message' as const, key: 'm:' + m.id, message: m }))
    : conv.entries,
)
const revision = computed(() => (calls.isViewingOld ? calls.viewingId ?? '' : conv.revision))
const resetKey = computed(() => (calls.isViewingOld ? 'old:' + calls.viewingId : 'live'))
</script>

<style scoped>
.main { flex: 1; min-width: 0; min-height: 0; overflow: hidden; display: flex; flex-direction: column; background: var(--bg-primary); }

.callbar { display: flex; align-items: center; gap: 14px; padding: 12px 20px; border-bottom: 1px solid var(--border-color); }
.status { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.state-name { font-size: 16px; font-weight: 600; }
.state-hint { font-size: 12.5px; color: var(--text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.meter { margin-top: 5px; height: 4px; width: min(160px, 100%); border-radius: 3px; background: var(--bg-tertiary); overflow: hidden; }
.meter span { display: block; height: 100%; border-radius: 3px; background: var(--success-color); transition: width 70ms linear; }

.stop { display: inline-flex; align-items: center; gap: 6px; border-radius: 20px; padding: 7px 14px; }
.callbtn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-width: 150px; height: 44px;
  padding: 0 22px; border-radius: 22px; font-size: 14.5px; font-weight: 600; flex-shrink: 0; border: none;
}
.callbtn--start { background: var(--accent-color); color: var(--accent-contrast); }
.callbtn--start:hover:not(:disabled) { background: var(--accent-hover); }
.callbtn--end { background: #cf3f3f; color: #fff; }
.callbtn--end:hover:not(:disabled) { background: #de4b4b; }
.callbtn:focus-visible { outline-offset: 3px; }

.oldbanner { display: flex; align-items: center; gap: 10px; padding: 8px 20px; background: var(--accent-soft); border-bottom: 1px solid var(--border-color); font-size: 13px; }
.old-text { flex: 1; min-width: 0; }
.oldbanner button { padding: 5px 14px; flex-shrink: 0; }

.empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 24px; text-align: center; color: var(--text-secondary); }
.empty p { margin: 0; }
.empty .big { font-size: 20px; font-weight: 600; color: var(--text-primary); }
.empty .hint { max-width: 380px; }
.spinner { width: 26px; height: 26px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; margin-bottom: 6px; }

@media (max-width: 640px) {
  .callbar { padding: 10px 12px; gap: 10px; }
  .callbtn { min-width: 0; padding: 0 16px; }
  .stop { padding: 7px 10px; }
}
</style>
