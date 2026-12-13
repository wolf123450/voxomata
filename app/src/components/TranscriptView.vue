<template>
  <div class="transcript-wrap">
    <div ref="scroller" class="transcript" role="log" aria-live="off" aria-label="Conversation" tabindex="0" @scroll.passive="onScroll">
      <div class="inner">
        <template v-for="e in entries" :key="e.key">
          <MessageItem v-if="e.kind === 'message'" :message="e.message" @copy="emit('copy', $event)" />
          <ActivityLine v-else :activity="e.activity" />
        </template>
      </div>
    </div>
    <transition name="modal-fade">
      <button v-if="!stick && entries.length" class="jump" type="button" @click="jump">
        <AppIcon :path="mdiArrowDown" :size="14" /> Jump to latest
      </button>
    </transition>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, nextTick, onMounted } from 'vue'
import { mdiArrowDown } from '@mdi/js'
import type { Entry } from '@/stores/conversation'
import type { Message } from '@/types'
import MessageItem from './MessageItem.vue'
import ActivityLine from './ActivityLine.vue'

const props = defineProps<{ entries: Entry[]; revision: number | string; resetKey: string }>()
const emit = defineEmits<{ copy: [Message] }>()

const scroller = ref<HTMLElement | null>(null)
const stick = ref(true)

function toBottom() {
  const el = scroller.value
  if (el) el.scrollTop = el.scrollHeight
}
function onScroll() {
  const el = scroller.value
  if (!el) return
  // A small slack so a fraction of a pixel does not count as "scrolled up".
  stick.value = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}
function jump() {
  stick.value = true
  toBottom()
}

watch(() => props.revision, async () => {
  if (!stick.value) return
  await nextTick()
  toBottom()
})
watch(() => props.resetKey, async () => {
  stick.value = true
  await nextTick()
  toBottom()
})
onMounted(toBottom)

defineExpose({ jump })
</script>

<style scoped>
.transcript-wrap { position: relative; flex: 1; min-height: 0; display: flex; }
.transcript { flex: 1; overflow-y: auto; padding: 16px 20px 8px; }
.transcript:focus-visible { outline-offset: -2px; }
.inner { display: flex; flex-direction: column; gap: 10px; max-width: 860px; margin: 0 auto; min-height: 100%; justify-content: flex-end; }
.jump {
  position: absolute; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: inline-flex; align-items: center; gap: 6px; padding: 6px 14px; border-radius: 20px;
  background: var(--bg-elevated); border-color: var(--border-strong); box-shadow: var(--shadow-md); font-size: 12px;
}
</style>
