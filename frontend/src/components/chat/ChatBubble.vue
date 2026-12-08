<template>
  <div class="chat-bubble" :class="role">
    <div class="avatar" :class="role">
      <BrandMark v-if="role === 'assistant'" :size="30" />
      <span v-else>我</span>
    </div>
    <div class="bubble-body">
      <div class="bubble-meta">{{ role === 'assistant' ? 'PowerAgent' : '你' }}</div>
      <div class="bubble-content">
        <slot />
      </div>
      <div v-if="role === 'assistant' && sources?.length" class="sources">
        <el-collapse>
          <el-collapse-item title="参考来源" name="sources">
            <ul>
              <li v-for="(src, i) in sources" :key="i">{{ src }}</li>
            </ul>
          </el-collapse-item>
        </el-collapse>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import BrandMark from '@/components/layout/BrandMark.vue'

defineProps<{
  role: 'user' | 'assistant'
  sources?: string[]
}>()
</script>

<style scoped>
.chat-bubble {
  display: flex;
  gap: 11px;
  margin-bottom: 20px;
}

.chat-bubble.user {
  flex-direction: row-reverse;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  margin-top: 17px;
  overflow: hidden;
  border-radius: 10px;
}

.avatar.user {
  color: #fffdf8;
  font-size: 11px;
  font-weight: 700;
  background: #1d2939;
  border: 1px solid #344054;
}

.bubble-body {
  max-width: min(76%, 780px);
}

.user .bubble-body {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.bubble-meta {
  margin: 0 0 5px 2px;
  color: #98a2b3;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.06em;
}

.user .bubble-meta {
  margin-right: 2px;
}

.bubble-content {
  padding: 12px 16px;
  color: var(--pa-text);
  font-size: 13.5px;
  line-height: 1.75;
  word-break: break-word;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: 4px 14px 14px;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.03);
}

.user .bubble-content {
  color: #f8fafc;
  background: linear-gradient(145deg, #273449, #1d2939);
  border-color: #344054;
  border-radius: 14px 4px 14px 14px;
  box-shadow: 0 10px 24px -22px rgba(16, 24, 40, 0.8);
}

.sources {
  margin-top: 7px;
  font-size: 11px;
}

.sources :deep(.el-collapse-item__header) {
  min-height: 30px;
  height: 30px;
  padding: 0 4px;
  color: var(--pa-muted);
  font-size: 11px;
  font-weight: 600;
  border-bottom: 0;
}

.sources :deep(.el-collapse-item__wrap) {
  border-bottom: 0;
}

.sources :deep(.el-collapse-item__content) {
  padding-bottom: 4px;
}

.sources ul {
  padding-left: 17px;
  margin: 0;
  color: var(--pa-text-soft);
  line-height: 1.7;
}

@media (max-width: 760px) {
  .bubble-body {
    max-width: calc(100% - 48px);
  }

  .bubble-content {
    padding: 11px 13px;
    font-size: 13px;
  }
}
</style>
