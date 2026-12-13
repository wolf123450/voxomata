<template>
  <div class="orb" :class="`orb--${state}`" :style="{ '--level': level.toFixed(2), '--size': size + 'px' }" role="img" :aria-label="`Status: ${stateLabel}`">
    <span class="ring ring-a"></span>
    <span class="ring ring-b"></span>
    <span class="spin"></span>
    <span class="core">
      <span class="bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>
    </span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { EngineState } from '@/types'

const props = withDefaults(defineProps<{ state: EngineState; level?: number; size?: number }>(), { level: 0, size: 56 })

const LABELS: Record<EngineState, string> = {
  loading: 'Loading', off: 'Off', listening: 'Listening', hearing: 'Hearing you', thinking: 'Thinking', speaking: 'Speaking',
}
const stateLabel = computed(() => LABELS[props.state])
</script>

<style scoped>
.orb {
  --c: var(--text-tertiary);
  position: relative;
  width: var(--size);
  height: var(--size);
  flex-shrink: 0;
  display: grid;
  place-items: center;
}
.orb--loading { --c: var(--text-tertiary); }
.orb--off { --c: var(--text-tertiary); }
.orb--listening { --c: var(--accent-color); }
.orb--hearing { --c: var(--success-color); }
.orb--thinking { --c: var(--warning-color); }
.orb--speaking { --c: #b392ff; }
[data-theme="light"] .orb--speaking { --c: #7447d6; }

.core {
  position: relative;
  width: 58%;
  height: 58%;
  border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, color-mix(in srgb, var(--c) 55%, white), var(--c) 70%);
  box-shadow: 0 0 calc(var(--size) * 0.35) color-mix(in srgb, var(--c) 45%, transparent);
  display: grid;
  place-items: center;
  transition: background var(--transition-normal), box-shadow var(--transition-normal), transform 90ms linear;
}
.orb--off .core { background: var(--bg-tertiary); box-shadow: inset 0 0 0 2px var(--border-strong); }
.orb--loading .core { background: var(--bg-tertiary); box-shadow: inset 0 0 0 2px var(--border-strong); }

/* The microphone level makes the core swell while you speak. */
.orb--hearing .core { transform: scale(calc(1 + var(--level) * 0.42)); }
.orb--listening .core { transform: scale(calc(1 + var(--level) * 0.9)); animation: breathe 3.2s ease-in-out infinite; }
@keyframes breathe { 50% { filter: brightness(1.18); } }

.ring {
  position: absolute; inset: 0; border-radius: 50%;
  border: 2px solid var(--c); opacity: 0; pointer-events: none;
}
.orb--hearing .ring-a { animation: ripple 1.5s ease-out infinite; }
.orb--hearing .ring-b { animation: ripple 1.5s ease-out 0.75s infinite; }
.orb--listening .ring-a { animation: ripple 3.6s ease-out infinite; opacity: 0; }
@keyframes ripple { 0% { transform: scale(0.62); opacity: 0.55; } 100% { transform: scale(1.12); opacity: 0; } }

.spin {
  position: absolute; inset: 2px; border-radius: 50%; opacity: 0; pointer-events: none;
  border: 2.5px solid transparent; border-top-color: var(--c); border-right-color: var(--c);
}
.orb--loading .spin, .orb--thinking .spin { opacity: 1; animation: spin 1s linear infinite; }
.orb--thinking .spin { animation-duration: 1.6s; }
.orb--thinking .core { animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { transform: scale(0.88); } }

.bars { display: none; align-items: center; gap: 2px; height: 46%; }
.bars i { display: block; width: 3px; border-radius: 2px; background: rgba(255, 255, 255, 0.92); height: 40%; }
.orb--speaking .bars { display: flex; }
.orb--speaking .bars i { animation: wave 0.9s ease-in-out infinite; }
.orb--speaking .bars i:nth-child(2) { animation-delay: -0.15s; }
.orb--speaking .bars i:nth-child(3) { animation-delay: -0.3s; }
.orb--speaking .bars i:nth-child(4) { animation-delay: -0.45s; }
.orb--speaking .bars i:nth-child(5) { animation-delay: -0.6s; }
@keyframes wave { 0%, 100% { height: 25%; } 50% { height: 100%; } }
.orb--speaking .ring-a { animation: ripple 2.2s ease-out infinite; }

@media (prefers-reduced-motion: reduce) {
  .orb .core { transform: none !important; animation: none !important; }
  .ring { display: none; }
  .orb--speaking .bars i { animation: none; height: 70%; }
  .orb--thinking .spin, .orb--loading .spin { animation: none; opacity: 1; }
}
</style>
