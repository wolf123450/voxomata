<template>
  <transition name="toast">
    <div
      v-if="ui.notification"
      class="notification"
      :class="`notification-${ui.notification.type}`"
      :role="ui.notification.type === 'error' ? 'alert' : 'status'"
      :aria-live="ui.notification.type === 'error' ? 'assertive' : 'polite'"
    >
      <AppIcon :path="icon" :size="18" class="notification-icon" />
      <span class="notification-message">{{ ui.notification.message }}</span>
      <button class="icon-btn btn-ghost" aria-label="Dismiss notification" @click="ui.hideNotification()">
        <AppIcon :path="mdiClose" :size="14" />
      </button>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { mdiCheckCircleOutline, mdiCloseCircleOutline, mdiAlertCircleOutline, mdiInformationOutline, mdiClose } from '@mdi/js'
import { useUIStore } from '@/stores/ui'

const ui = useUIStore()
const icon = computed(() => {
  switch (ui.notification?.type) {
    case 'success': return mdiCheckCircleOutline
    case 'error': return mdiCloseCircleOutline
    case 'warning': return mdiAlertCircleOutline
    default: return mdiInformationOutline
  }
})
</script>

<style scoped>
.notification {
  position: fixed; bottom: 20px; right: 20px; max-width: min(420px, calc(100vw - 40px));
  display: flex; align-items: center; gap: 10px; padding: 10px 12px 10px 14px;
  background: var(--bg-elevated); border: 1px solid var(--border-color); border-left-width: 4px;
  border-radius: var(--radius-md); box-shadow: var(--shadow-lg); z-index: 2000;
}
.notification-success { border-left-color: var(--success-color); }
.notification-success .notification-icon { color: var(--success-color); }
.notification-error { border-left-color: var(--error-color); }
.notification-error .notification-icon { color: var(--error-color); }
.notification-warning { border-left-color: var(--warning-color); }
.notification-warning .notification-icon { color: var(--warning-color); }
.notification-info { border-left-color: var(--info-color); }
.notification-info .notification-icon { color: var(--info-color); }
.notification-icon { flex-shrink: 0; }
.notification-message { flex: 1; font-size: 13px; overflow-wrap: anywhere; }
.toast-enter-active, .toast-leave-active { transition: opacity var(--transition-normal), transform var(--transition-normal); }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(12px); }
</style>
