<template>
  <div class="routing-card">
    <div class="routing-header">
      <el-icon class="routing-icon"><Connection /></el-icon>
      <span class="routing-title">路由决策</span>
      <el-tag :type="confidenceTagType" size="small" class="confidence-tag">
        {{ Math.round(confidence * 100) }}% 置信度
      </el-tag>
    </div>
    <div class="routing-body">
      <div class="routing-agent">
        <span class="label">识别意图</span>
        <el-tag :type="agentTagType" size="small" class="agent-tag">
          <el-icon class="agent-tag__icon">
            <component :is="agentIcon[agentType]" />
          </el-icon>
          {{ agentDisplay }}
        </el-tag>
      </div>
      <div class="routing-reason">
        <span class="label">判断依据</span>
        <span class="reason-text">{{ reason }}</span>
      </div>
      <div class="routing-mode">
        <span class="label">执行模式</span>
        <span class="mode-text">{{ modeDisplay }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import {
  ChatDotRound,
  Connection,
  Document,
  Microphone,
  Postcard,
} from '@element-plus/icons-vue'

const props = defineProps<{
  agentType: string
  agentDisplay: string
  confidence: number
  reason: string
  executionMode: string
}>()

const agentIcon: Record<string, any> = {
  qa: ChatDotRound,
  calc: Document,
  review: Postcard,
  defense: Microphone,
}

const agentTagType = computed(() => {
  const map: Record<string, string> = {
    qa: 'success', calc: 'warning', review: 'info', defense: 'danger',
  }
  return map[props.agentType] ?? 'info'
})

const confidenceTagType = computed(() => {
  if (props.confidence >= 0.85) return 'success'
  if (props.confidence >= 0.65) return 'warning'
  return 'danger'
})

const modeDisplay = computed(() => {
  const map: Record<string, string> = {
    single: '单 Agent 直达',
    pipeline: '多 Agent 协同',
    clarify: '需要澄清',
  }
  return map[props.executionMode] ?? props.executionMode
})
</script>

<style scoped>
.routing-card {
  padding: 12px 15px;
  margin: 0 0 12px 45px;
  font-size: 12px;
  background: #fbf7ee;
  border: 1px solid #e7d9c3;
  border-radius: 12px;
}

.routing-header {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 9px;
  color: var(--pa-primary-strong);
  font-weight: 700;
}

.routing-icon {
  font-size: 13px;
}

.routing-title {
  flex: 1;
  letter-spacing: 0.02em;
}

.confidence-tag {
  font-size: 10px;
}

.routing-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.routing-agent,
.routing-reason,
.routing-mode {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.label {
  min-width: 52px;
  flex-shrink: 0;
  color: #98a2b3;
  font-size: 10px;
  font-weight: 650;
}

.reason-text,
.mode-text {
  color: var(--pa-text-soft);
  line-height: 1.6;
}

.agent-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.agent-tag__icon {
  font-size: 11px;
}

@media (max-width: 760px) {
  .routing-card {
    margin-left: 0;
  }
}
</style>
