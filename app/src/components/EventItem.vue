<template>
  <div class="event" :class="`event--${event.kind}`">
    <div class="head">
      <AppIcon :path="ICON[event.kind] ?? mdiInformationOutline" :size="15" class="icon" />
      <span class="title">{{ event.title }}</span>
      <time class="when" :datetime="event.time">{{ when ?? formatTime(event.time) }}</time>
      <button v-if="removable" type="button" class="remove btn-ghost" :aria-label="`Clear: ${event.title}`" title="Clear" @click="emit('remove')"><AppIcon :path="mdiClose" :size="13" /></button>
    </div>
    <p v-if="event.text" class="text" :class="{ 'text--short': long && !open }">{{ event.text }}</p>
    <button v-if="long" type="button" class="more btn-ghost" :aria-expanded="open" @click="open = !open">{{ open ? 'Show less' : 'Show all' }}</button>
    <button v-if="canOpen" type="button" class="more go btn-ghost" @click="session.open(event.agent_id!)">Open session</button>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { mdiSendCheckOutline, mdiReplyOutline, mdiHandBackRight, mdiCheckCircleOutline, mdiAlertCircleOutline, mdiInformationOutline, mdiClose, mdiNoteTextOutline } from '@mdi/js'
import type { AppEvent, EventKind } from '@/types'
import { useAgentsStore } from '@/stores/agents'
import { useSessionStore } from '@/stores/session'
import { formatTime } from '@/utils/format'

const props = defineProps<{ event: AppEvent; when?: string; removable?: boolean }>()
const emit = defineEmits<{ remove: [] }>()
const ICON: Record<EventKind, string> = { sent: mdiSendCheckOutline, reply: mdiReplyOutline, blocked: mdiHandBackRight, finished: mdiCheckCircleOutline, failed: mdiAlertCircleOutline, memory: mdiNoteTextOutline }
const open = ref(false)
const session = useSessionStore()
const agents = useAgentsStore()
const canOpen = computed(() => !!props.event.agent_id && props.event.agent_id !== session.id && agents.items.some((a) => a.id === props.event.agent_id))
const long = computed(() => props.event.text.length > 160 || props.event.text.split('\n').length > 3)
</script>

<style scoped>
.event { padding: 8px 11px; border-radius: var(--radius-md); background: var(--bg-card); border: 1px solid var(--border-color); border-left: 3px solid var(--accent-color); }
.event--blocked { border-left-color: var(--warning-color); }
.event--finished { border-left-color: var(--success-color); }
.event--failed { border-left-color: var(--error-color); }
.head { display: flex; align-items: flex-start; gap: 7px; }
.icon { flex-shrink: 0; margin-top: 1px; color: var(--accent-color); }
.event--blocked .icon { color: var(--warning-color); }
.event--finished .icon { color: var(--success-color); }
.event--failed .icon { color: var(--error-color); }
.title { flex: 1; min-width: 0; font-size: 12.5px; font-weight: 600; overflow-wrap: anywhere; }
.remove { padding: 3px; margin: -2px -5px 0 -2px; color: var(--text-tertiary); line-height: 0; }
.when { font-size: 11px; color: var(--text-tertiary); white-space: nowrap; }
.text { margin: 4px 0 0; font-size: 12.5px; line-height: 1.5; color: var(--text-secondary); white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; }
.text--short { display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.more { margin-top: 2px; padding: 2px 0; font-size: 11.5px; color: var(--accent-color); }
.more + .go { margin-left: 14px; }
</style>
