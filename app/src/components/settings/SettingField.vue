<template>
  <div class="field" :class="{ 'field--wide': wide, 'field--error': !!error }" :data-field="field.key">
    <div class="meta">
      <div class="label-row">
        <label :id="`${uid}-label`" :for="`${uid}-control`" class="label">{{ field.label }}</label>
        <span v-if="field.applies === 'next_call'" class="badge" :title="nextCallNote">Next call</span>
        <button v-if="!isDefault" type="button" class="reset btn-ghost" :aria-label="`Reset ${field.label} to its default`" title="Reset to default" @click="settings.reset(field.key)">
          <AppIcon :path="mdiRestore" :size="13" /> Reset
        </button>
      </div>
      <p v-if="field.help" :id="`${uid}-help`" class="help">{{ field.help }}</p>
      <p v-if="field.applies === 'next_call' && engine.inCall" class="note" role="note">
        <AppIcon :path="mdiInformationOutline" :size="13" /> A call is running. This takes effect on your next call.
      </p>
    </div>

    <div class="control">
      <!-- bool -->
      <button
        v-if="field.type === 'bool'"
        :id="`${uid}-control`"
        type="button"
        role="switch"
        class="switch"
        :class="{ on: value === true }"
        :aria-checked="value === true"
        :aria-describedby="field.help ? `${uid}-help` : undefined"
        @click="settings.set(field.key, !(value === true))"
      ><span class="knob"></span><span class="sr-only">{{ value === true ? 'On' : 'Off' }}</span></button>

      <!-- number -->
      <div v-else-if="field.type === 'number'" class="number">
        <input
          class="slider"
          type="range"
          :min="field.min"
          :max="field.max"
          :step="field.step ?? 'any'"
          :value="numValue"
          :aria-label="`${field.label} slider`"
          :style="{ '--pct': pct + '%' }"
          @input="onSlider(($event.target as HTMLInputElement).value)"
        />
        <div class="num-entry">
          <input
            :id="`${uid}-control`"
            class="num"
            type="text"
            inputmode="decimal"
            :value="text"
            :aria-invalid="invalid"
            :aria-describedby="invalid ? `${uid}-range` : undefined"
            @input="onType(($event.target as HTMLInputElement).value)"
            @blur="text = fmt(numValue)"
          />
          <span class="unit">{{ field.unit }}</span>
        </div>
        <span v-if="invalid" :id="`${uid}-range`" class="range-hint" role="alert">Use a value from {{ field.min }} to {{ field.max }}.</span>
      </div>

      <!-- choice -->
      <div v-else-if="field.type === 'choice' && field.custom" class="custom">
        <select :id="`${uid}-control`" :value="typing ? -1 : choiceIndex" :aria-describedby="field.help ? `${uid}-help` : undefined" @change="onCustomChoice(($event.target as HTMLSelectElement).value)">
          <option v-for="(o, i) in field.options ?? []" :key="i" :value="i">{{ o.label }}</option>
          <option value="-1">Other…</option>
        </select>
        <input
          v-if="typing || choiceIndex === -1"
          ref="customInput"
          type="text"
          class="custom-value"
          placeholder="Name of the model"
          spellcheck="false"
          autocomplete="off"
          autocapitalize="off"
          :value="choiceIndex === -1 ? String(value ?? '') : ''"
          :aria-label="`${field.label}, other`"
          @change="onCustomValue(($event.target as HTMLInputElement).value)"
        />
      </div>
      <select
        v-else-if="field.type === 'choice'"
        :id="`${uid}-control`"
        :value="choiceIndex"
        :aria-describedby="field.help ? `${uid}-help` : undefined"
        @change="onChoice(($event.target as HTMLSelectElement).value)"
      >
        <option v-if="choiceIndex === -1" value="-1" disabled>{{ String(value ?? '') || 'Not set' }}</option>
        <option v-for="(o, i) in field.options ?? []" :key="i" :value="i">{{ o.label }}</option>
      </select>

      <!-- text -->
      <textarea
        v-else-if="field.type === 'text' && field.multiline"
        :id="`${uid}-control`"
        rows="4"
        :value="String(value ?? '')"
        :aria-describedby="field.help ? `${uid}-help` : undefined"
        @input="settings.set(field.key, ($event.target as HTMLTextAreaElement).value)"
      ></textarea>
      <input
        v-else-if="field.type === 'text'"
        :id="`${uid}-control`"
        type="text"
        :value="String(value ?? '')"
        @input="settings.set(field.key, ($event.target as HTMLInputElement).value)"
      />

      <!-- list -->
      <ListEditor v-else-if="field.type === 'list'" :model-value="listValue" :label="field.label" :folders="field.folders" @update:model-value="settings.set(field.key, $event)" />

      <p v-else class="hint">This kind of setting ({{ field.type }}) is not supported by this version of the app.</p>
    </div>

    <p v-if="error" class="error" role="alert"><AppIcon :path="mdiAlertCircleOutline" :size="14" /> {{ error }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { mdiRestore, mdiInformationOutline, mdiAlertCircleOutline } from '@mdi/js'
import type { SettingField } from '@/types'
import { useSettingsStore } from '@/stores/settings'
import { useEngineStore } from '@/stores/engine'
import ListEditor from './ListEditor.vue'

const props = defineProps<{ field: SettingField }>()
const settings = useSettingsStore()
const engine = useEngineStore()
const uid = `sf-${props.field.key}`
const nextCallNote = 'A running call keeps the old value until the next call.'

const value = computed(() => settings.valueOf(props.field.key))
const isDefault = computed(() => settings.isDefault(props.field))
const error = computed(() => settings.errors[props.field.key])
const wide = computed(() => props.field.type === 'list' || (props.field.type === 'text' && props.field.multiline))

// number
const numValue = computed(() => (typeof value.value === 'number' ? value.value : Number(props.field.default) || 0))
const decimals = computed(() => {
  const s = String(props.field.step ?? 1)
  return s.includes('.') ? s.split('.')[1].length : 0
})
function fmt(v: number): string {
  return Number.isFinite(v) ? String(Number(v.toFixed(Math.max(decimals.value, 2)))) : ''
}
const text = ref(fmt(numValue.value))
const invalid = ref(false)
watch(numValue, (v) => {
  if (document.activeElement?.id !== `${uid}-control`) text.value = fmt(v)
  invalid.value = false
})
const pct = computed(() => {
  const min = props.field.min ?? 0
  const max = props.field.max ?? 1
  return max > min ? Math.max(0, Math.min(100, ((numValue.value - min) / (max - min)) * 100)) : 0
})
function onSlider(raw: string) {
  const v = Number(raw)
  text.value = fmt(v)
  invalid.value = false
  settings.set(props.field.key, v)
}
function onType(raw: string) {
  text.value = raw
  const v = Number(raw.replace(',', '.'))
  const ok = raw.trim() !== '' && Number.isFinite(v) && v >= (props.field.min ?? -Infinity) && v <= (props.field.max ?? Infinity)
  invalid.value = !ok
  if (ok) settings.set(props.field.key, v)
}

// choice
const choiceIndex = computed(() => (props.field.options ?? []).findIndex((o) => o.value === value.value))
function onChoice(raw: string) {
  const o = (props.field.options ?? [])[Number(raw)]
  if (o) settings.set(props.field.key, o.value)
}

// choice that also takes a typed value
const typing = ref(false) // Other was chosen, and nothing is typed yet
const customInput = ref<HTMLInputElement | null>(null)
async function onCustomChoice(raw: string) {
  typing.value = raw === '-1'
  if (!typing.value) return onChoice(raw)
  await nextTick()
  customInput.value?.focus()
}
function onCustomValue(raw: string) {
  if (!raw.trim()) return
  settings.set(props.field.key, raw.trim())
  typing.value = false
}

// list, rules
const listValue = computed(() => (Array.isArray(value.value) ? (value.value as string[]) : []))
</script>

<style scoped>
.field { display: grid; grid-template-columns: minmax(0, 1fr) minmax(220px, 340px); gap: 6px 24px; padding: 14px 0; border-top: 1px solid var(--border-color); align-items: start; }
.field:first-child { border-top: none; }
.field--wide { grid-template-columns: minmax(0, 1fr); }
.meta { min-width: 0; }
.label-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.label { font-size: 14px; font-weight: 600; }
.badge { font-size: 10.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; padding: 1px 8px; border-radius: 10px; background: var(--bg-tertiary); color: var(--text-secondary); }
.reset { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; font-size: 12px; border: none; }
.help { margin: 2px 0 0; font-size: 12.5px; color: var(--text-secondary); }
.note { margin: 5px 0 0; display: flex; align-items: center; gap: 5px; font-size: 12px; color: var(--warning-color); }
.control { min-width: 0; }
.field--wide .control { max-width: 640px; }
.error { grid-column: 1 / -1; display: flex; align-items: center; gap: 6px; margin: 2px 0 0; padding: 7px 10px; border-radius: var(--radius-md); background: var(--error-soft); color: var(--error-color); font-size: 12.5px; }
.field--error .control { opacity: 0.9; }

select, textarea, .custom-value { width: 100%; }
.custom { display: flex; flex-direction: column; gap: 6px; }
.custom-value { font-family: var(--mono); font-size: 12.5px; }
textarea { min-height: 84px; }

.switch { position: relative; width: 44px; height: 24px; padding: 0; border-radius: 12px; background: var(--bg-tertiary); border: 1px solid var(--border-strong); transition: background var(--transition-fast); }
.switch.on { background: var(--accent-color); border-color: var(--accent-color); }
.knob { position: absolute; top: 2px; left: 2px; width: 18px; height: 18px; border-radius: 50%; background: #fff; box-shadow: var(--shadow-sm); transition: transform var(--transition-fast); }
.switch.on .knob { transform: translateX(20px); }
.switch:hover:not(:disabled) { background: var(--bg-card-hover); }
.switch.on:hover:not(:disabled) { background: var(--accent-hover); }

.number { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.num-entry { display: inline-flex; align-items: center; gap: 6px; }
.num { width: 76px; text-align: right; font-variant-numeric: tabular-nums; }
.num[aria-invalid="true"] { border-color: var(--error-color); }
.unit { font-size: 12.5px; color: var(--text-secondary); min-width: 28px; }
.range-hint { flex-basis: 100%; font-size: 12px; color: var(--error-color); }
.slider { flex: 1; min-width: 110px; padding: 0; height: 22px; accent-color: var(--accent-color); background: transparent; border: none; box-shadow: none; }
.slider:focus { box-shadow: none; }

@media (max-width: 700px) { .field { grid-template-columns: minmax(0, 1fr); } }
</style>
