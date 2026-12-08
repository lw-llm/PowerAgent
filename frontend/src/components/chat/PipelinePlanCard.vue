<template>
  <div class="pipeline-card">
    <div class="pipeline-header">
      <span class="pipeline-icon"><el-icon><Share /></el-icon></span>
      <div class="pipeline-heading">
        <span class="pipeline-kicker">MULTI-AGENT PIPELINE</span>
        <span class="pipeline-title">{{ title }}</span>
      </div>
      <el-tag type="warning" size="small" class="pipeline-tag">多 Agent 协同</el-tag>
    </div>

    <p class="pipeline-intro">{{ intro }}</p>

    <div class="pipeline-steps">
      <div
        v-for="(step, index) in steps"
        :key="step.step"
        class="step-wrapper"
      >
        <div class="step-card">
          <div class="step-left">
            <div class="step-badge" :class="`step-badge--${step.agent_type}`">
              <el-icon>
                <component :is="agentIcon[step.agent_type] ?? Share" />
              </el-icon>
            </div>
            <div class="step-info">
              <div class="step-label">
                <span class="step-num pa-mono">STEP {{ step.step }}</span>
                <span class="step-name">{{ step.label }}</span>
              </div>
              <div class="step-desc">{{ step.desc }}</div>
              <div class="step-tip">
                <el-icon><InfoFilled /></el-icon>
                {{ step.tip }}
              </div>
            </div>
          </div>
          <el-button
            type="primary"
            :plain="step.step > 1"
            size="small"
            class="step-btn"
            @click="router.push(step.action_url)"
          >
            {{ step.action_label }} →
          </el-button>
        </div>

        <div v-if="index < steps.length - 1" class="step-arrow">
          <el-icon><ArrowDown /></el-icon>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
import {
  ArrowDown,
  ChatDotRound,
  Document,
  InfoFilled,
  Microphone,
  Postcard,
  Share,
} from '@element-plus/icons-vue'

defineProps<{
  title: string
  intro: string
  steps: Array<{
    step: number
    agent_type: string
    label: string
    desc: string
    action_label: string
    action_url: string
    tip: string
  }>
}>()

const router = useRouter()

const agentIcon: Record<string, any> = {
  review: Postcard,
  defense: Microphone,
  calc: Document,
  qa: ChatDotRound,
}
</script>

<style scoped>
.pipeline-card {
  padding: 15px 16px;
  margin: 0 0 14px;
  font-size: 12px;
  background:
    linear-gradient(135deg, rgba(245, 158, 11, 0.055), transparent 54%),
    #fbf7ee;
  border: 1px solid #e7d9c3;
  border-radius: 14px;
}

.pipeline-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.pipeline-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  color: var(--pa-primary);
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 8px;
}

.pipeline-heading {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 1px;
}

.pipeline-kicker {
  color: #b6aa94;
  font-family: var(--pa-mono);
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 0.09em;
}

.pipeline-title {
  overflow: hidden;
  color: var(--pa-ink);
  font-size: 13px;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pipeline-tag {
  flex-shrink: 0;
  font-size: 10px;
}

.pipeline-intro {
  margin: 0 0 12px;
  color: var(--pa-muted);
  font-size: 12px;
  line-height: 1.65;
}

.pipeline-steps {
  display: flex;
  flex-direction: column;
}

.step-wrapper {
  display: flex;
  flex-direction: column;
}

.step-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 12px;
  background: var(--pa-card);
  border: 1px solid #eadfcd;
  border-radius: 10px;
}

.step-left {
  display: flex;
  flex: 1;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}

.step-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  color: var(--pa-primary);
  background: #fdf3e3;
  border-radius: 9px;
}

.step-badge--review { color: #0f766e; background: #f0fdfa; }
.step-badge--defense { color: #9f1239; background: #fff1f2; }
.step-badge--calc { color: #92400e; background: #fffbeb; }
.step-badge--qa { color: #1d4ed8; background: #eff6ff; }

.step-badge .el-icon {
  font-size: 16px;
}

.step-info {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 3px;
}

.step-label {
  display: flex;
  align-items: center;
  gap: 6px;
}

.step-num {
  padding: 1px 5px;
  color: #98a2b3;
  font-size: 8px;
  background: #f4eee1;
  border-radius: 4px;
}

.step-name {
  color: var(--pa-text);
  font-size: 12px;
  font-weight: 700;
}

.step-desc {
  color: var(--pa-muted);
  font-size: 11px;
  line-height: 1.55;
}

.step-tip {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--pa-primary-strong);
  font-size: 10px;
  line-height: 1.5;
}

.step-btn {
  flex-shrink: 0;
}

.step-arrow {
  display: flex;
  justify-content: center;
  padding: 4px 0;
  color: #c9b99f;
  font-size: 14px;
}

@media (max-width: 760px) {
  .step-card {
    align-items: flex-start;
    flex-direction: column;
  }

  .step-btn {
    align-self: flex-end;
  }
}
</style>
