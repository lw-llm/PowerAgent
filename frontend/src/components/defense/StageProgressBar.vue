<template>
  <div class="stage-bar">
    <div
      v-for="(stage, i) in stages"
      :key="stage.key"
      class="stage-item"
      :class="{
        done: stageOrder.indexOf(stage.key) < currentIndex,
        active: stage.key === current,
        pending: stageOrder.indexOf(stage.key) > currentIndex,
      }"
    >
      <div class="stage-dot">
        <el-icon v-if="stageOrder.indexOf(stage.key) < currentIndex"><Check /></el-icon>
        <span v-else>{{ i + 1 }}</span>
      </div>
      <div class="stage-label">{{ stage.label }}</div>
      <div v-if="i < stages.length - 1" class="stage-line" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Check } from '@element-plus/icons-vue'

const stages = [
  { key: 'warmup', label: '热身' },
  { key: 'tech_base', label: '技术基础' },
  { key: 'project', label: '项目深挖' },
  { key: 'closing', label: '总结' },
  { key: 'finished', label: '完成' },
]

const stageOrder = stages.map(s => s.key)

const props = defineProps<{ current: string }>()

const currentIndex = computed(() => stageOrder.indexOf(props.current))
</script>

<style scoped>
.stage-bar {
  display: flex;
  align-items: center;
  padding: 14px 0;
  position: relative;
}

.stage-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  position: relative;
  flex: 1;
}

.stage-dot {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: #98a2b3;
  font-family: var(--pa-mono);
  font-size: 11px;
  font-weight: 650;
  background: #fbf8f1;
  border: 1.5px solid #d8cdb9;
  border-radius: 50%;
  z-index: 1;
  transition: all 0.2s ease;
}

.stage-item.done .stage-dot {
  color: #fff;
  background: var(--pa-teal);
  border-color: var(--pa-teal);
}

.stage-item.active .stage-dot {
  color: #1a1206;
  background: var(--pa-amber);
  border-color: var(--pa-amber);
  box-shadow: 0 0 0 5px rgba(245, 158, 11, 0.14);
}

.stage-label {
  margin-top: 6px;
  color: var(--pa-muted);
  font-size: 10px;
}

.stage-item.active .stage-label {
  color: var(--pa-primary-strong);
  font-weight: 700;
}

.stage-item.done .stage-label {
  color: var(--pa-teal);
}

.stage-line {
  position: absolute;
  top: 14px;
  left: 50%;
  width: 100%;
  height: 1px;
  background: #e3dac9;
  z-index: 0;
}

.stage-item.done .stage-line {
  background: var(--pa-teal);
}
</style>
