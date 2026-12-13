<template>
  <EventItem v-if="message.role === 'notice' && message.kind" :event="(message as AppEvent & Message)" :data-message-id="message.id" class="event" />
  <div v-else-if="message.role === 'notice'" class="notice" :data-message-id="message.id">
    <span>{{ message.text }}</span>
  </div>
  <article
    v-else
    class="msg"
    :class="[`msg--${message.role}`, { 'msg--interrupted': message.interrupted, 'msg--partial': !message.final }]"
    :data-message-id="message.id"
    :aria-label="`${who} said`"
  >
    <header class="msg-head">
      <span class="who">{{ who }}</span>
      <time class="when" :datetime="message.time">{{ formatTime(message.time) }}</time>
      <span v-if="message.interrupted" class="tag" title="This reply was cut off before it finished">
        <AppIcon :path="mdiContentCut" :size="11" /> interrupted
      </span>
    </header>
    <p class="text">{{ message.text }}<span v-if="!message.final && message.text" class="caret" aria-hidden="true"></span><span v-else-if="!message.final" class="typing" aria-label="Writing"><i></i><i></i><i></i></span></p>
    <button class="copy icon-btn btn-ghost" type="button" aria-label="Copy this message" title="Copy message" @click="emit('copy', message)">
      <AppIcon :path="mdiContentCopy" :size="14" />
    </button>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { mdiContentCopy, mdiContentCut } from '@mdi/js'
import type { AppEvent, Message } from '@/types'
import EventItem from './EventItem.vue'
import { formatTime, roleName } from '@/utils/format'

const props = defineProps<{ message: Message }>()
const emit = defineEmits<{ copy: [Message] }>()
const who = computed(() => roleName(props.message.role))
</script>

<style scoped>
.event { align-self: center; width: min(560px, 92%); }
.notice { text-align: center; margin: 6px 0; }
.notice span { display: inline-block; font-size: 12px; color: var(--text-tertiary); padding: 2px 12px; border-radius: 20px; background: var(--bg-secondary); }

.msg {
  position: relative; max-width: min(720px, 88%); padding: 10px 14px 11px;
  border-radius: var(--radius-lg); border: 1px solid var(--border-color);
  background: var(--assistant-bubble); animation: fadeIn 200ms ease-out;
}
.msg--user { align-self: flex-end; background: var(--user-bubble); border-color: transparent; border-bottom-right-radius: 4px; }
.msg--assistant { align-self: flex-start; border-bottom-left-radius: 4px; }
.msg--error { align-self: stretch; max-width: none; background: var(--error-soft); border-color: var(--error-color); }
.msg--error .who { color: var(--error-color); }

.msg-head { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; }
.who { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.msg--user .who { color: var(--accent-color); }
.when { font-size: 11px; color: var(--text-tertiary); }
.tag { display: inline-flex; align-items: center; gap: 3px; font-size: 11px; color: var(--warning-color); }

.text { white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; font-size: 14.5px; line-height: 1.55; color: var(--text-primary); }
.msg--partial .text { color: var(--text-secondary); }
.msg--interrupted { border-style: dashed; border-color: var(--border-strong); }
.msg--interrupted .text { color: var(--text-secondary); }

.caret { display: inline-block; width: 7px; height: 1em; margin-left: 2px; vertical-align: -2px; background: var(--accent-color); border-radius: 1px; animation: blink 1s steps(2) infinite; }
@keyframes blink { 50% { opacity: 0; } }
.typing { display: inline-flex; gap: 4px; padding: 4px 0; }
.typing i { width: 6px; height: 6px; border-radius: 50%; background: var(--text-tertiary); animation: dot 1.2s ease-in-out infinite; }
.typing i:nth-child(2) { animation-delay: 0.15s; }
.typing i:nth-child(3) { animation-delay: 0.3s; }
@keyframes dot { 40% { transform: translateY(-4px); opacity: 0.4; } }

.copy { position: absolute; top: 4px; right: 4px; opacity: 0; transition: opacity var(--transition-fast); }
.msg:hover .copy, .msg:focus-within .copy { opacity: 1; }
.copy:focus-visible { opacity: 1; }
@media (hover: none) { .copy { opacity: 0.6; } }
</style>
