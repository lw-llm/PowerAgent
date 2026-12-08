<template>
  <div class="dimension-card" :class="toneClass">
    <div class="dim-header">
      <span class="dim-name">{{ dimension }}</span>
      <span class="dim-weight">权重 {{ (weight * 100).toFixed(0) }}%</span>
    </div>

    <div class="dim-body">
      <div class="score-ring" :style="{ '--score': score, '--tone': toneColor }">
        <div class="score-ring__inner">
          <span class="score-val pa-mono">{{ score }}</span>
        </div>
      </div>
      <div class="dim-status">
        <span class="dim-status__label">{{ scoreLabel }}</span>
        <span class="dim-status__meta">
          {{ issues.length ? `${issues.length} 条问题` : '暂无问题' }}
        </span>
      </div>
    </div>

    <div v-if="issues.length" class="issue-list">
      <div v-for="(issue, i) in issues" :key="i" class="issue-item">
        <el-icon><Warning /></el-icon>
        <span>{{ issue }}</span>
      </div>
    </div>

    <div v-if="suggestions.length" class="suggestion-list">
      <div v-for="(s, i) in suggestions" :key="i" class="suggestion-item">
        <el-icon><CircleCheck /></el-icon>
        <span>{{ s }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Warning, CircleCheck } from '@element-plus/icons-vue'

const props = defineProps<{
  dimension: string
  score: number
  weight: number
  issues: string[]
  suggestions: string[]
}>()

const toneColor = computed(() => {
  if (props.score >= 80) return '#0f766e'
  if (props.score >= 60) return '#b45309'
  return '#b91c1c'
})

const toneClass = computed(() => {
  if (props.score >= 80) return 'is-good'
  if (props.score >= 60) return 'is-warn'
  return 'is-bad'
})

const scoreLabel = computed(() => {
  if (props.score >= 80) return '良好'
  if (props.score >= 60) return '需关注'
  return '需返工'
})
</script>

<style scoped>
.dimension-card {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 17px 18px;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: 14px;
}

.dim-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.dim-name {
  color: var(--pa-ink);
  font-size: 13px;
  font-weight: 750;
}

.dim-weight {
  color: #98a2b3;
  font-size: 9px;
  font-weight: 600;
}

.dim-body {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 13px 0 12px;
}

.score-ring {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 66px;
  height: 66px;
  flex-shrink: 0;
  background: conic-gradient(var(--tone) calc(var(--score) * 1%), #ece4d5 0);
  border-radius: 50%;
}

.score-ring__inner {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  width: 54px;
  height: 54px;
  background: var(--pa-card);
  border-radius: 50%;
}

.score-val {
  color: var(--tone);
  font-size: 21px;
  font-weight: 700;
  line-height: 1;
}


.dim-status {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.dim-status__label {
  color: var(--tone);
  font-size: 12px;
  font-weight: 700;
}

.dim-status__meta {
  color: var(--pa-muted);
  font-size: 10px;
}

.issue-list,
.suggestion-list {
  padding-top: 10px;
  border-top: 1px solid var(--pa-line);
}

.issue-item,
.suggestion-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 5px;
  color: var(--pa-text-soft);
  font-size: 11px;
  line-height: 1.55;
}

.issue-item .el-icon {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--pa-danger);
}

.suggestion-item .el-icon {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--pa-teal);
}
</style>
