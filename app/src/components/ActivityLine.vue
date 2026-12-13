<template>
  <div class="activity" :class="`activity--${activity.state}`">
    <span class="icon" aria-hidden="true">
      <span v-if="activity.state === 'running'" class="spinner"></span>
      <AppIcon v-else :path="activity.state === 'done' ? mdiCheck : mdiAlertCircleOutline" :size="13" />
    </span>
    <span class="label">{{ activity.label }}</span>
    <span class="sr-only">{{ activity.state }}</span>
  </div>
</template>

<script setup lang="ts">
import { mdiCheck, mdiAlertCircleOutline } from '@mdi/js'
import type { Activity } from '@/types'
defineProps<{ activity: Activity }>()
</script>

<style scoped>
.activity { display: flex; align-items: center; gap: 7px; align-self: flex-start; margin: 0 0 0 6px; font-size: 12px; color: var(--text-tertiary); }
.icon { display: inline-flex; width: 14px; justify-content: center; }
.activity--done .icon { color: var(--success-color); }
.activity--failed { color: var(--error-color); }
.spinner { width: 11px; height: 11px; border-radius: 50%; border: 2px solid var(--border-strong); border-top-color: var(--accent-color); animation: spin 0.9s linear infinite; }
</style>
