<template>
  <div class="rules">
    <p v-if="!modelValue.length" class="hint">No project may make changes. Agents are read-only everywhere.</p>
    <div v-for="(r, i) in modelValue" :key="i" class="rule">
      <div class="rule-head">
        <input
          type="text"
          :value="r.folder"
          :aria-label="`Folder for rule ${i + 1}`"
          class="folder"
          @change="update(i, { folder: ($event.target as HTMLInputElement).value })"
        />
        <button type="button" class="icon-btn btn-ghost" :aria-label="`Choose folder for rule ${i + 1}`" title="Browse…" @click="browse(i)"><AppIcon :path="mdiFolderOpenOutline" :size="15" /></button>
        <button type="button" class="icon-btn btn-ghost" :aria-label="`Remove rule for ${r.folder}`" title="Remove this rule" @click="remove(i)"><AppIcon :path="mdiTrashCanOutline" :size="15" /></button>
      </div>
      <div class="sec-label">Allowed tools</div>
      <TagInput :model-value="r.allowed_tools" :label="`Allowed tools for ${r.folder}`" placeholder="Add a tool, for example Edit" @update:model-value="update(i, { allowed_tools: $event })" />
    </div>
    <div class="add">
      <input v-model="draft" type="text" placeholder="Folder where agents may make changes" aria-label="Folder to add a rule for" class="folder" @keydown.enter.prevent="add(draft)" />
      <button type="button" @click="browseNew"><AppIcon :path="mdiFolderOpenOutline" :size="14" /> Browse…</button>
      <button type="button" :disabled="!draft.trim()" @click="add(draft)">Add project</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { mdiFolderOpenOutline, mdiTrashCanOutline } from '@mdi/js'
import type { ProjectRule } from '@/types'
import { pickFolder } from '@/utils/files'
import TagInput from './TagInput.vue'

const props = defineProps<{ modelValue: ProjectRule[] }>()
const emit = defineEmits<{ 'update:modelValue': [ProjectRule[]] }>()
const draft = ref('')

function update(i: number, patch: Partial<ProjectRule>) {
  emit('update:modelValue', props.modelValue.map((r, k) => (k === i ? { ...r, ...patch } : r)))
}
function remove(i: number) {
  emit('update:modelValue', props.modelValue.filter((_, k) => k !== i))
}
function add(folder: string) {
  const f = folder.trim()
  if (!f) return
  draft.value = ''
  emit('update:modelValue', [...props.modelValue, { folder: f, allowed_tools: [] }])
}
async function browse(i: number) {
  const p = await pickFolder()
  if (p) update(i, { folder: p })
}
async function browseNew() {
  const p = await pickFolder()
  if (p) add(p)
}
</script>

<style scoped>
.rules { display: flex; flex-direction: column; gap: 10px; }
.rule { display: flex; flex-direction: column; gap: 6px; padding: 10px; border: 1px solid var(--border-color); border-radius: var(--radius-md); background: var(--bg-secondary); }
.rule-head { display: flex; gap: 4px; align-items: center; }
.folder { flex: 1; min-width: 0; font-family: var(--mono); font-size: 12px; }
.add { display: flex; gap: 6px; flex-wrap: wrap; }
.add .folder { min-width: 160px; }
</style>
