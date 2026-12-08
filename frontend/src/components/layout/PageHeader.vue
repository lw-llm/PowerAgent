<template>
  <header class="page-header">
    <div class="page-header__main">
      <div v-if="eyebrow" class="page-header__eyebrow">{{ eyebrow }}</div>
      <h1 class="page-header__title">{{ title }}</h1>
      <p v-if="description" class="page-header__desc">{{ description }}</p>
    </div>
    <div v-if="$slots.default" class="page-header__actions">
      <slot />
    </div>
  </header>
</template>

<script setup lang="ts">
defineProps<{
  eyebrow?: string
  title: string
  description?: string
}>()
</script>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 28px;
  margin-bottom: 26px;
}

.page-header__main {
  min-width: 0;
}

.page-header__eyebrow {
  margin-bottom: 7px;
  color: var(--pa-primary);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.18em;
  line-height: 1.4;
  text-transform: uppercase;
}

.page-header__title {
  margin: 0;
  color: var(--pa-ink);
  font-size: clamp(27px, 3vw, 38px);
  font-weight: 800;
  letter-spacing: -0.035em;
  line-height: 1.15;
}

.page-header__desc {
  max-width: 700px;
  margin: 9px 0 0;
  color: var(--pa-muted);
  font-size: 14px;
  line-height: 1.75;
}

.page-header__actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
}

@media (max-width: 760px) {
  .page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: 14px;
    margin-bottom: 20px;
  }

  .page-header__title {
    font-size: 27px;
  }
}
</style>
