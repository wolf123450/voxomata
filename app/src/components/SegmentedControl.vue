<template>
  <div class="segments" role="tablist" :aria-label="label">
    <button
      v-for="(o, i) in options"
      :id="`${id}-tab-${o.value}`"
      :key="o.value"
      ref="buttons"
      type="button"
      role="tab"
      :aria-selected="modelValue === o.value"
      :aria-controls="`${id}-panel`"
      :tabindex="modelValue === o.value ? 0 : -1"
      :class="{ on: modelValue === o.value }"
      @click="emit('update:modelValue', o.value)"
      @keydown.left.prevent="move(i - 1)"
      @keydown.right.prevent="move(i + 1)"
    >
      {{ o.label }}
      <span v-if="o.badge" class="badge" :class="`badge--${o.tone}`">{{ o.badge }}<span class="sr-only"> {{ o.badgeLabel }}</span></span>
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

export interface Segment { value: string; label: string; badge?: number; badgeLabel?: string; tone?: 'warning' | 'accent' }
const props = defineProps<{ id: string; label: string; options: Segment[]; modelValue: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const buttons = ref<HTMLButtonElement[]>([])

function move(to: number) {
  const i = (to + props.options.length) % props.options.length
  emit('update:modelValue', props.options[i].value)
  buttons.value[i]?.focus()
}
</script>

<style scoped>
.segments { flex: 1; display: flex; gap: 3px; padding: 3px; border-radius: var(--radius-md); background: var(--bg-tertiary); }
button { flex: 1; display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 5px 8px; border: none; border-radius: 8px; background: transparent; color: var(--text-secondary); font-weight: 600; transition: background var(--transition-fast), color var(--transition-fast); }
button:hover { color: var(--text-primary); }
button.on { background: var(--bg-card-hover); color: var(--text-primary); box-shadow: 0 0 0 1px var(--border-strong), var(--shadow-sm); }
.badge { min-width: 18px; padding: 0 5px; border-radius: 9px; font-size: 11px; line-height: 18px; text-align: center; }
.badge--warning { background: var(--warning-soft); color: var(--warning-color); }
.badge--accent { background: var(--accent-soft); color: var(--accent-color); }
</style>
