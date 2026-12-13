<template>
  <div class="memory">
    <h3 id="memory-notes">Notes{{ memory.notes.length ? ` (${memory.notes.length})` : '' }}</h3>
    <p class="help">Say "remember that…" in a call, or add a note here. {{ engine.inCall ? 'A change made here reaches Claude in the next call.' : 'Each call starts with all of them.' }}</p>

    <p v-if="!memory.received" class="none"><span class="spinner" aria-hidden="true"></span> Loading…</p>
    <p v-else-if="memory.problem" class="error" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="14" /> {{ memory.problem }} Nothing is remembered until it is repaired or removed.</p>
    <template v-else>
      <form class="add" @submit.prevent="add">
        <input v-model="draft" type="text" :maxlength="NOTE_LENGTH" placeholder="Add a note" aria-label="Add a note" autocomplete="off" />
        <button type="submit" :disabled="!draft.trim()">Add</button>
      </form>

      <p v-if="!memory.notes.length" class="none">Claude does not remember anything yet.</p>
      <template v-else>
        <div class="tools">
          <input v-model="memory.query" type="search" placeholder="Search notes" aria-label="Search notes" autocomplete="off" />
          <select v-model="memory.sort" aria-label="Sort notes">
            <option v-for="s in SORTS" :key="s.value" :value="s.value">{{ s.label }}</option>
          </select>
          <button v-if="memory.shown.length > 1" type="button" class="btn-danger" @click="ask(memory.shown.map((n) => n.id))">
            {{ memory.filtered ? `Delete shown (${memory.shown.length})` : 'Delete all' }}
          </button>
        </div>
        <div v-if="confirming && confirming.length > 1" class="confirm" role="alertdialog" aria-label="Delete notes?" @keydown.esc.stop="confirming = null">
          <span>Delete {{ confirming.length }} notes for good?</span>
          <button type="button" class="btn-danger" @click="remove">Delete</button>
          <button type="button" class="keep" @click="confirming = null">Keep</button>
        </div>
        <ul v-if="memory.shown.length" aria-labelledby="memory-notes">
          <li v-for="n in memory.shown" :key="n.id">
            <form v-if="editing === n.id" class="edit" @submit.prevent="change(n)" @keydown.esc.stop="editing = null">
              <input v-model="text" class="edit-box" type="text" :maxlength="NOTE_LENGTH" aria-label="Change the note" autocomplete="off" />
              <button type="submit" :disabled="!text.trim()">Save</button>
              <button type="button" @click="editing = null">Cancel</button>
            </form>
            <div v-else-if="confirming?.length === 1 && confirming[0] === n.id" class="confirm confirm--row" role="alertdialog" aria-label="Delete this note?" @keydown.esc.stop="confirming = null">
              <span>{{ n.text }}</span>
              <button type="button" class="btn-danger" @click="remove">Delete</button>
              <button type="button" class="keep" @click="confirming = null">Keep</button>
            </div>
            <template v-else>
              <span class="text">{{ n.text }}</span>
              <time class="when" :datetime="n.time" :title="formatDateTime(n.time)">{{ formatDate(n.time) }}</time>
              <button type="button" class="icon-btn btn-ghost" :aria-label="`Change: ${n.text}`" title="Change" @click="edit(n)"><AppIcon :path="mdiPencilOutline" :size="15" /></button>
              <button type="button" class="icon-btn btn-ghost" :aria-label="`Delete: ${n.text}`" title="Delete" @click="ask([n.id])"><AppIcon :path="mdiDeleteOutline" :size="15" /></button>
            </template>
          </li>
        </ul>
        <p v-else class="none">No note matches. <button type="button" @click="memory.query = ''">Show all</button></p>
      </template>

      <template v-if="memory.feedback.length">
        <h3 id="memory-feedback">Feedback not sent yet</h3>
        <p class="help">Comments from a call that ended before they were sent. Say "let's go on with my feedback" in a call.</p>
        <ul aria-labelledby="memory-feedback">
          <li v-for="f in memory.feedback" :key="f.about" class="list">
            <details>
              <summary>{{ f.about }} <span class="when">{{ f.comments.length === 1 ? '1 comment' : `${f.comments.length} comments` }}, {{ formatDate(f.time) }}</span></summary>
              <ol><li v-for="(c, i) in f.comments" :key="i">{{ c }}</li></ol>
            </details>
            <template v-if="dropping === f.about">
              <button type="button" class="btn-danger" @click="drop">Discard</button>
              <button type="button" class="keep" @click="dropping = null">Keep</button>
            </template>
            <button v-else type="button" class="btn-ghost" :aria-label="`Discard the feedback about ${f.about}`" @click="askDrop(f.about)">Discard…</button>
          </li>
        </ul>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { mdiAlertCircleOutline, mdiDeleteOutline, mdiPencilOutline } from '@mdi/js'
import type { Note } from '@/types'
import { SORTS, tidy, useMemoryStore } from '@/stores/memory'
import { useEngineStore } from '@/stores/engine'
import { formatDate, formatDateTime } from '@/utils/format'

const NOTE_LENGTH = 300 // the same as in voice/memory.py
const memory = useMemoryStore()
const engine = useEngineStore()

const draft = ref('')
const text = ref('')
const editing = ref<string | null>(null)
const confirming = ref<string[] | null>(null)
const dropping = ref<string | null>(null)
const focus = (selector: string) => nextTick(() => document.querySelector<HTMLElement>(`.memory ${selector}`)?.focus())

function add() {
  if (memory.has(draft.value)) draft.value = ''
  else if (draft.value.trim()) memory.saveNote(draft.value)
}
function edit(n: Note) {
  confirming.value = null
  editing.value = n.id
  text.value = n.text
  focus('.edit-box')
}
function change(n: Note) {
  if (tidy(text.value) === n.text) editing.value = null
  else if (text.value.trim()) memory.saveNote(text.value, n.id)
}
// A box closes only when the engine has saved its text. If it refuses, the text stays and a message says why.
watch(() => memory.notes, () => {
  if (draft.value.trim() && memory.has(draft.value)) draft.value = ''
  if (editing.value && (memory.has(text.value) || !memory.notes.some((n) => n.id === editing.value))) editing.value = null
})

function ask(ids: string[]) {
  editing.value = null
  confirming.value = ids
  focus('.keep')
}
function remove() {
  if (confirming.value) memory.remove(confirming.value)
  confirming.value = null
}
function askDrop(about: string) {
  dropping.value = about
  focus('.list .keep')
}
function drop() {
  if (dropping.value) memory.dropFeedback(dropping.value)
  dropping.value = null
}
</script>

<style scoped>
.memory { padding: 14px 0; border-top: 1px solid var(--border-color); }
h3 { margin: 0; }
h3#memory-feedback { margin-top: 18px; }
.help { margin: 2px 0 10px; font-size: 12.5px; color: var(--text-secondary); }
.add, .tools, .edit { display: flex; gap: 6px; flex-wrap: wrap; }
.add { margin-bottom: 8px; }
.add input, .tools input, .edit input { flex: 1; min-width: 160px; }
.edit { width: 100%; }
ul { list-style: none; margin-top: 8px; border: 1px solid var(--border-color); border-radius: var(--radius-md); max-height: 420px; overflow-y: auto; }
ul > li { display: flex; align-items: center; gap: 6px; padding: 7px 8px 7px 12px; }
ul > li + li { border-top: 1px solid var(--border-color); }
.text { flex: 1; min-width: 0; font-size: 13px; overflow-wrap: anywhere; user-select: text; }
.when { font-size: 11.5px; font-weight: 400; color: var(--text-tertiary); white-space: nowrap; }
.confirm { display: flex; align-items: center; gap: 6px; margin-top: 8px; padding: 8px 10px; border-radius: var(--radius-md); background: var(--bg-tertiary); font-size: 13px; }
.confirm--row { width: 100%; margin: 0; padding: 4px 8px; }
.confirm span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.list { align-items: flex-start !important; }
.list details { flex: 1; min-width: 0; padding: 4px 0; font-size: 13px; }
.list summary { cursor: pointer; }
.list ol { margin: 6px 0 2px 22px; color: var(--text-secondary); overflow-wrap: anywhere; user-select: text; }
.none { padding: 14px 0 6px; font-size: 13px; color: var(--text-secondary); display: flex; align-items: center; gap: 10px; }
.spinner { width: 16px; height: 16px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
.error { display: flex; align-items: center; gap: 6px; padding: 7px 10px; border-radius: var(--radius-md); background: var(--error-soft); color: var(--error-color); font-size: 12.5px; }
</style>
