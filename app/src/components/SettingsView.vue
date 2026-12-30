<template>
  <section class="settings" aria-labelledby="settings-title">
    <div class="inner">
      <header class="top">
        <h1 id="settings-title">Settings</h1>
        <button type="button" @click="ui.showSettings(false)"><AppIcon :path="mdiArrowLeft" :size="15" /> Back</button>
      </header>

      <div class="search">
        <AppIcon :path="mdiMagnify" :size="16" class="search-icon" />
        <label class="sr-only" for="settings-search">Search settings</label>
        <input id="settings-search" v-model="settings.query" type="search" placeholder="Search settings" autocomplete="off" />
      </div>

      <p v-if="engine.inCall" class="callnote" role="note">
        <AppIcon :path="mdiInformationOutline" :size="15" /> A call is running. Settings marked <span class="badge">Next call</span> will apply when you start the next one.
      </p>

      <section v-if="showAppearance" class="group" aria-labelledby="g-appearance">
        <h2 id="g-appearance">Appearance</h2>
        <div class="field-row">
          <div>
            <div class="label" id="theme-label">Theme</div>
            <p class="help">Only this window uses it. Follow system uses the setting of your computer.</p>
          </div>
          <div class="seg" role="radiogroup" aria-labelledby="theme-label">
            <button v-for="o in THEMES" :key="o.value" type="button" role="radio" :aria-checked="ui.themePref === o.value" :class="{ on: ui.themePref === o.value }" @click="ui.setTheme(o.value)">
              <AppIcon :path="o.icon" :size="14" /> {{ o.label }}
            </button>
          </div>
        </div>
      </section>

      <UpdateSettings v-if="showUpdates" />

      <div v-if="!settings.received" class="empty"><span class="spinner" aria-hidden="true"></span> Loading settings from the engine…</div>
      <template v-else>
        <p v-if="!settings.visibleGroups.length && !showAppearance && !showUpdates" class="empty">No setting matches "{{ settings.query }}".</p>
        <section v-for="g in settings.visibleGroups" :key="g.id" class="group" :aria-labelledby="`g-${g.id}`">
          <div class="group-head">
            <h2 :id="`g-${g.id}`">{{ g.label }}</h2>
            <button v-if="g.id === 'voice'" type="button" :disabled="engine.state !== 'off' && engine.state !== 'listening'" title="Speak a sample with the current voice settings" @click="engine.previewVoice()">
              <AppIcon :path="mdiVolumeHigh" :size="15" /> Preview voice
            </button>
          </div>
          <SettingField v-for="f in g.fields" :key="f.key" :field="f" />
          <MemoryEditor v-if="g.id === 'memory'" />
        </section>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { mdiArrowLeft, mdiMagnify, mdiInformationOutline, mdiVolumeHigh, mdiWeatherNight, mdiWhiteBalanceSunny, mdiThemeLightDark } from '@mdi/js'
import { useSettingsStore } from '@/stores/settings'
import { useEngineStore } from '@/stores/engine'
import { useUIStore, type ThemePref } from '@/stores/ui'
import SettingField from './settings/SettingField.vue'
import MemoryEditor from './settings/MemoryEditor.vue'
import UpdateSettings from './settings/UpdateSettings.vue'

const settings = useSettingsStore()
const engine = useEngineStore()
const ui = useUIStore()

const THEMES: { value: ThemePref; label: string; icon: string }[] = [
  { value: 'dark', label: 'Dark', icon: mdiWeatherNight },
  { value: 'light', label: 'Light', icon: mdiWhiteBalanceSunny },
  { value: 'system', label: 'Follow system', icon: mdiThemeLightDark },
]
const matches = (words: string) => words.includes(settings.query.trim().toLowerCase())
const showAppearance = computed(() => matches('appearance theme dark light system'))
const showUpdates = computed(() => matches('updates update automatically new version release install'))
</script>

<style scoped>
.settings { flex: 1; min-width: 0; overflow-y: auto; background: var(--bg-primary); }
.inner { max-width: 820px; margin: 0 auto; padding: 22px 28px 60px; }
.top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.search { position: relative; margin-bottom: 14px; position: sticky; top: 0; z-index: 2; background: var(--bg-primary); padding: 4px 0 8px; }
.search input { width: 100%; padding-left: 34px; }
.search-icon { position: absolute; left: 11px; top: 50%; transform: translateY(-50%); margin-top: -2px; color: var(--text-tertiary); pointer-events: none; z-index: 1; }
.callnote { display: flex; align-items: center; gap: 8px; padding: 9px 12px; margin-bottom: 14px; border-radius: var(--radius-md); background: var(--warning-soft); color: var(--text-primary); font-size: 13px; }
.badge { font-size: 10.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; padding: 1px 8px; border-radius: 10px; background: var(--bg-tertiary); color: var(--text-secondary); }
.group { margin-bottom: 22px; padding: 6px 20px 8px; border: 1px solid var(--border-color); border-radius: var(--radius-lg); background: var(--bg-card); }
.group-head { display: flex; align-items: center; justify-content: space-between; padding: 12px 0 0; gap: 12px; }
.group h2 { padding: 12px 0 4px; font-size: 16px; margin: 0; }
.group-head h2 { padding: 0; }
.group-head button { display: inline-flex; align-items: center; gap: 6px; }
.field-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 10px 0 14px; flex-wrap: wrap; }
.label { font-size: 14px; font-weight: 600; }
.help { font-size: 12.5px; color: var(--text-secondary); margin: 2px 0 0; }
.seg { display: inline-flex; border: 1px solid var(--border-strong); border-radius: var(--radius-md); overflow: hidden; }
.seg button { border: none; border-radius: 0; background: transparent; display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; }
.seg button + button { border-left: 1px solid var(--border-strong); }
.seg button.on { background: var(--accent-color); color: var(--accent-contrast); }
.seg button:focus-visible { outline-offset: -2px; }
.empty { padding: 30px; text-align: center; color: var(--text-secondary); display: flex; align-items: center; justify-content: center; gap: 10px; }
.spinner { width: 18px; height: 18px; border-radius: 50%; border: 3px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
@media (max-width: 640px) { .inner { padding: 16px 12px 40px; } .group { padding: 4px 12px 6px; } }
</style>
