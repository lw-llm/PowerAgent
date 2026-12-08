<template>
  <span class="brand-mark" :style="{ width: `${size}px`, height: `${size}px` }" aria-hidden="true">
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M16 3.5v25" />
      <path d="M9.5 28.5 16 3.5l6.5 25" />
      <path d="M6.5 12.5h19" />
      <path d="M4.5 20.5h23" />
      <path d="M10.8 16.8h10.4" />
    </svg>
  </span>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    size?: number
  }>(),
  { size: 38 },
)
</script>

<style scoped>
.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: #111827;
  background: linear-gradient(145deg, #fbbf24 0%, #d97706 100%);
  border: 1px solid rgba(253, 230, 138, 0.8);
  border-radius: 11px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.42),
    0 8px 18px -10px rgba(245, 158, 11, 0.7);
}

.brand-mark svg {
  width: 62%;
  height: 62%;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
