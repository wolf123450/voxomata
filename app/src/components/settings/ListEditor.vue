<template>
  <div class="list">
    <ul v-if="modelValue.length" class="rows">
      <li v-for="(item, i) in modelValue" :key="i" class="row">
        <input type="text" :value="item" :aria-label="`${label}, item ${i + 1}`" @change="edit(i, ($event.target as HTMLInputElement).value)" />
        <button type="button" class="icon-btn btn-ghost" :aria-label="`Remove ${item}`" title="Remove" @click="remove(i)"><AppIcon :path="mdiClose" :size="14" /></button>
      </li>
    </ul>
    <p v-else class="hint">Nothing here yet.</p>
    <div class="add">
      <input v-model="draft" type="text" :placeholder="folders ? 'Folder path' : 'Add an item'" :aria-label="`Add to ${label}`" @keydown.enter.prevent="add" />
      <button v-if="folders" type="button" @click="browse"><AppIcon :path="mdiFolderOpenOutline" :size="14" /> Browse…</button>
      <button type="button" :disabled="!draft.trim()" @click="add">Add</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { mdiClose, mdiFolderOpenOutline } from '@mdi/js'
import { pickFolder } from '@/utils/files'

const props = defineProps<{ modelValue: string[]; label: string; folders?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [string[]] }>()
const draft = ref('')

function add() {
  const t = draft.value.trim()
  if (!t) return
  draft.value = ''
  emit('update:modelValue', [...props.modelValue, t])
}
function edit(i: number, v: string) {
  const next = [...props.modelValue]
  next[i] = v
  emit('update:modelValue', next.filter((s) => s.trim() !== ''))
}
function remove(i: number) {
  emit('update:modelValue', props.modelValue.filter((_, k) => k !== i))
}
async function browse() {
  const p = await pickFolder()
  if (p) emit('update:modelValue', [...props.modelValue, p])
}
</script>

<style scoped>
.list { display: flex; flex-direction: column; gap: 8px; }
.rows { list-style: none; display: flex; flex-direction: column; gap: 5px; }
.row { display: flex; gap: 4px; align-items: center; }
.row input, .add input { flex: 1; min-width: 0; font-family: var(--mono); font-size: 12px; }
.add { display: flex; gap: 6px; flex-wrap: wrap; }
.add input { min-width: 140px; }
</style>
