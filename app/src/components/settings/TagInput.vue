<template>
  <div class="tags">
    <ul v-if="modelValue.length" class="chips">
      <li v-for="(t, i) in modelValue" :key="t + i" class="chip">
        <code>{{ t }}</code>
        <button type="button" class="x" :aria-label="`Remove ${t}`" @click="remove(i)"><AppIcon :path="mdiClose" :size="11" /></button>
      </li>
    </ul>
    <div class="add">
      <input v-model="draft" type="text" :placeholder="placeholder" :aria-label="label" @keydown.enter.prevent="add" @blur="add" />
      <button type="button" :disabled="!draft.trim()" @click="add">Add</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { mdiClose } from '@mdi/js'

const props = defineProps<{ modelValue: string[]; label: string; placeholder?: string }>()
const emit = defineEmits<{ 'update:modelValue': [string[]] }>()
const draft = ref('')

function add() {
  const t = draft.value.trim()
  if (!t) return
  draft.value = ''
  if (!props.modelValue.includes(t)) emit('update:modelValue', [...props.modelValue, t])
}
function remove(i: number) {
  emit('update:modelValue', props.modelValue.filter((_, k) => k !== i))
}
</script>

<style scoped>
.tags { display: flex; flex-direction: column; gap: 6px; }
.chips { list-style: none; display: flex; flex-wrap: wrap; gap: 6px; }
.chip { display: inline-flex; align-items: center; gap: 2px; padding: 1px 2px 1px 4px; border-radius: 14px; background: var(--bg-tertiary); }
.chip code { background: none; }
.x { padding: 3px; border: none; background: none; border-radius: 50%; display: inline-flex; color: var(--text-tertiary); }
.x:hover:not(:disabled) { background: var(--bg-card-hover); color: var(--error-color); }
.add { display: flex; gap: 6px; }
.add input { flex: 1; min-width: 0; font-family: var(--mono); font-size: 12px; }
</style>
