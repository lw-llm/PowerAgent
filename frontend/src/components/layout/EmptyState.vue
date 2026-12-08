<template>
  <div class="empty-state">
    <div class="empty-art" aria-hidden="true">
      <svg viewBox="0 0 96 80" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="17" y="14" width="50" height="56" rx="5" stroke="currentColor" stroke-width="1.6" />
        <path d="M27 28h30M27 37h30M27 46h19" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
        <rect x="35" y="9" width="44" height="53" rx="5" fill="var(--pa-card)" stroke="currentColor" stroke-width="1.6" />
        <path d="M45 22h24M45 31h24M45 40h15" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
        <path d="M68 52l7 7 12-13" stroke="var(--pa-amber)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </div>
    <p class="empty-title">{{ title }}</p>
    <p v-if="description" class="empty-desc">{{ description }}</p>
    <div v-if="$slots.default" class="empty-action">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string
    description?: string
  }>(),
  { description: '' },
)
</script>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 36px 16px 40px;
  text-align: center;
}

.empty-art {
  width: 86px;
  height: 72px;
  margin-bottom: 13px;
  color: #c7bba6;
}

.empty-art svg {
  display: block;
  width: 100%;
  height: 100%;
}

.empty-title {
  margin: 0;
  color: var(--pa-ink);
  font-size: 13px;
  font-weight: 700;
}

.empty-desc {
  max-width: 360px;
  margin: 6px 0 0;
  color: var(--pa-muted);
  font-size: 10px;
  line-height: 1.65;
}

.empty-action {
  margin-top: 14px;
}
</style>
