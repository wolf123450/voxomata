<template>
  <div v-if="item.role === 'note'" class="note"><span>{{ item.text }}</span></div>
  <div v-else-if="item.role === 'tool'" class="step" :class="`step--${state}`">
    <button type="button" class="line btn-ghost" :aria-expanded="open" @click="open = !open">
      <span class="mark" aria-hidden="true">
        <span v-if="state === 'running'" class="spin"></span>
        <AppIcon v-else :path="ICON[state]" :size="13" />
      </span>
      <strong>{{ item.name }}</strong>
      <span class="about truncate">{{ item.about }}</span>
      <span class="sr-only">{{ state }}</span>
      <AppIcon :path="open ? mdiChevronUp : mdiChevronDown" :size="14" class="chevron" />
    </button>
    <div v-if="item.questions?.length" class="ask">
      <div v-for="(q, n) in item.questions" :key="n">
        <p>{{ q.question }}</p>
        <ul><li v-for="o in q.options" :key="o">{{ o }}</li></ul>
      </div>
    </div>
    <!-- eslint-disable-next-line vue/no-v-html -->
    <div v-if="item.plan" class="ask markdown" @click="onLink" v-html="renderMarkdown(item.plan)"></div>
    <div v-if="open" class="details">
      <pre v-if="item.input" tabindex="0" aria-label="What it was asked to do">{{ item.input }}</pre>
      <pre v-if="item.output" tabindex="0" aria-label="Result">{{ item.output }}</pre>
      <p v-else class="hint">{{ state === 'running' ? 'No result yet.' : 'No output.' }}</p>
    </div>
  </div>
  <article v-else class="msg" :class="`msg--${item.role}`" :data-message-id="item.id">
    <header>
      <span class="who">{{ item.role === 'user' ? 'You' : item.role === 'error' ? 'Problem' : 'Claude' }}</span>
      <time :datetime="item.time" :title="formatDateTime(item.time)">{{ formatTime(item.time) }}</time>
      <button class="copy icon-btn btn-ghost" type="button" aria-label="Copy this message" title="Copy message" @click="emit('copy')"><AppIcon :path="mdiContentCopy" :size="13" /></button>
    </header>
    <p v-if="item.role === 'user'" class="plain">{{ item.text }}</p>
    <!-- eslint-disable-next-line vue/no-v-html -->
    <div v-else class="markdown" @click="onLink" v-html="renderMarkdown(item.text)"></div>
  </article>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { mdiAlertCircleOutline, mdiCheck, mdiChevronDown, mdiChevronUp, mdiContentCopy, mdiMinus } from '@mdi/js'
import type { SessionItem } from '@/types'
import { useUIStore } from '@/stores/ui'
import { copyText } from '@/utils/clipboard'
import { formatDateTime, formatTime } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps<{ item: SessionItem; active: boolean }>()
const emit = defineEmits<{ copy: [] }>()
const ui = useUIStore()
const open = ref(false)
const ICON = { done: mdiCheck, failed: mdiAlertCircleOutline, stopped: mdiMinus }
// Without a result in a session that does nothing, it was cut off.
const state = computed(() => (props.item.state === 'running' && !props.active ? 'stopped' : props.item.state ?? 'done'))

/** A link would replace the whole app, so it is copied instead. */
async function onLink(e: MouseEvent) {
  const link = (e.target as Element).closest('a')
  if (!link) return
  e.preventDefault()
  const ok = await copyText(link.getAttribute('href') ?? '')
  ui.notify(ok ? 'Link copied' : 'Could not copy the link', ok ? 'success' : 'error', 1800)
}
</script>

<style scoped>
.note { text-align: center; margin: 4px 0; }
.note span { display: inline-block; max-width: 100%; font-size: 12px; color: var(--text-secondary); padding: 3px 12px; border-radius: 12px; background: var(--bg-secondary); white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; }

.step { min-width: 0; }
.line { display: flex; align-items: center; gap: 7px; width: 100%; padding: 3px 8px; font-size: 12.5px; font-weight: 400; text-align: left; border-radius: var(--radius-sm); }
.line strong { flex-shrink: 0; font-weight: 600; }
.about { flex: 1; min-width: 0; color: var(--text-tertiary); font-family: var(--mono); font-size: 11.5px; }
.mark { display: inline-flex; width: 14px; justify-content: center; flex-shrink: 0; color: var(--success-color); }
.step--stopped .mark { color: var(--text-tertiary); }
.step--failed .mark { color: var(--error-color); }
.spin { width: 11px; height: 11px; border-radius: 50%; border: 2px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
.chevron { flex-shrink: 0; color: var(--text-tertiary); }
.details { display: flex; flex-direction: column; gap: 6px; margin: 4px 0 8px 29px; }
.details pre { max-height: 320px; overflow: auto; padding: 9px 12px; border-radius: var(--radius-sm); border: 1px solid var(--border-color); background: var(--bg-secondary); font-size: 12px; line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; }
.ask { margin: 4px 0 8px 29px; padding: 10px 14px; border-radius: var(--radius-md); border: 1px solid var(--border-strong); background: var(--bg-card); font-size: 13.5px; user-select: text; }
.step--running .ask { border-color: var(--warning-color); background: var(--warning-soft); }
.ask p { font-weight: 600; }
.ask ul { padding-left: 20px; margin: 4px 0; }

.msg { min-width: 0; padding: 4px 8px; }
.msg--user { margin: 6px 0; padding: 9px 14px; border-radius: var(--radius-md); background: var(--user-bubble); }
.msg--error { padding: 9px 14px; border-radius: var(--radius-md); border: 1px solid var(--error-color); background: var(--error-soft); }
header { display: flex; align-items: center; gap: 8px; height: 22px; }
.who { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.msg--user .who { color: var(--accent-color); }
time { font-size: 11px; color: var(--text-tertiary); }
.copy { margin-left: auto; padding: 4px; opacity: 0; transition: opacity var(--transition-fast); }
.msg:hover .copy, .copy:focus-visible { opacity: 1; }
@media (hover: none) { .copy { opacity: 0.6; } }
.plain { white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; font-size: 14px; line-height: 1.55; }

.markdown { font-size: 14px; line-height: 1.55; overflow-wrap: anywhere; user-select: text; }
.markdown :deep(:is(p, ul, ol, pre, blockquote, .table, h1, h2, h3, h4)) { margin: 0 0 9px; }
.markdown :deep(> :last-child) { margin-bottom: 0; }
.markdown :deep(:is(h1, h2, h3, h4)) { margin-top: 14px; font-size: 15px; }
.markdown :deep(:is(ul, ol)) { padding-left: 22px; }
.markdown :deep(li > :is(ul, ol, p)) { margin-bottom: 2px; }
.markdown :deep(pre) { padding: 10px 12px; overflow-x: auto; border-radius: var(--radius-sm); border: 1px solid var(--border-color); background: var(--bg-secondary); font-size: 12px; line-height: 1.45; overflow-wrap: normal; }
.markdown :deep(pre code) { padding: 0; background: none; }
.markdown :deep(a) { color: var(--accent-color); }
.markdown :deep(blockquote) { padding-left: 12px; border-left: 3px solid var(--border-strong); color: var(--text-secondary); }
.markdown :deep(.table) { overflow-x: auto; }
.markdown :deep(table) { border-collapse: collapse; font-size: 13px; }
.markdown :deep(:is(th, td)) { padding: 5px 10px; border: 1px solid var(--border-color); text-align: left; }
.markdown :deep(hr) { border: 0; border-top: 1px solid var(--border-color); margin: 12px 0; }
</style>
