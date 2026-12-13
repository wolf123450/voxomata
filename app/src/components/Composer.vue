<template>
  <form class="composer" @submit.prevent="submit">
    <label class="sr-only" for="composer-input">Type a message to Claude</label>
    <textarea
      id="composer-input"
      ref="box"
      v-model="text"
      rows="1"
      :disabled="!engine.inCall"
      :placeholder="engine.inCall ? 'Type instead of speaking' : 'Start a call to talk or type'"
      title="Enter sends, Shift+Enter adds a line"
      @keydown.enter.exact.prevent="submit"
      @input="grow"
    ></textarea>
    <button type="submit" class="btn-primary send" :disabled="!engine.inCall || !text.trim()" aria-label="Send message">
      <AppIcon :path="mdiSend" :size="16" />
    </button>
  </form>
</template>

<script setup lang="ts">
import { ref, nextTick } from 'vue'
import { mdiSend } from '@mdi/js'
import { useEngineStore } from '@/stores/engine'

const engine = useEngineStore()
const text = ref('')
const box = ref<HTMLTextAreaElement | null>(null)
const emit = defineEmits<{ sent: [] }>()

function grow() {
  const el = box.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120) + 'px'
}

function submit() {
  if (engine.sendText(text.value)) {
    text.value = ''
    emit('sent')
    nextTick(grow)
  }
}

defineExpose({ focus: () => box.value?.focus() })
</script>

<style scoped>
.composer { position: relative; display: flex; align-items: flex-end; gap: 8px; padding: 10px 20px 14px; max-width: 900px; width: 100%; margin: 0 auto; }
textarea { flex: 1; resize: none; max-height: 120px; padding: 10px 14px; border-radius: 20px; line-height: 1.4; font-size: 14px; }
textarea:disabled { opacity: 0.6; cursor: not-allowed; }
.send { width: 40px; height: 40px; padding: 0; border-radius: 50%; display: grid; place-items: center; flex-shrink: 0; }
</style>
