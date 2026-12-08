<template>
  <div class="calc-result pa-page">
    <el-page-header @back="router.push('/calc')" title="返回" content="校验结果" />

    <div v-if="loading" class="loading-state">
      <el-skeleton :rows="8" animated />
    </div>

    <template v-else-if="review">
      <!-- 状态提示 -->
      <el-alert
        v-if="review.pre_review_summary"
        :title="statusTitle"
        :type="statusAlertType"
        :closable="false"
        style="margin: 16px 0"
      />

      <!-- 总分卡片 -->
      <el-row :gutter="16" style="margin-bottom: 16px">
        <el-col :span="6">
          <el-card class="score-card">
            <div class="score-num">
              {{ review.pre_review_summary?.total_score ?? '--' }}
              <span class="score-full">/ {{ review.pre_review_summary?.full_score ?? '--' }}</span>
            </div>
            <div class="score-label">{{ review.status === 'published' ? '最终得分' : 'AI 预判定' }}</div>
          </el-card>
        </el-col>
        <el-col :span="18" v-if="review.issue_tags?.length">
          <el-card>
            <div class="weak-title">高频问题</div>
            <div class="weak-tags">
              <el-tag
                v-for="wp in review.issue_tags"
                :key="wp.tag"
                type="danger"
                size="small"
                style="margin: 4px"
              >
                {{ wp.tag }}（命中 {{ wp.hit_count }} 条）
              </el-tag>
            </div>
            <div v-if="review.issue_tags_summary" class="weak-summary">
              {{ review.issue_tags_summary }}
            </div>
          </el-card>
        </el-col>
      </el-row>

      <!-- 逐题详情 -->
      <el-card>
        <template #header>逐条校验详情</template>
        <el-collapse>
          <el-collapse-item
            v-for="q in review.pre_review_summary?.by_question"
            :key="q.item_id"
            :name="q.item_id"
          >
            <template #title>
              <div class="q-title">
                <span>第 {{ q.item_no }} 条（{{ typeLabel(q.item_type) }}）</span>
                <el-tag
                  type="success"
                  size="small"
                  style="margin-left: 8px"
                >
                  {{ q.final_score ?? q.score }} / {{ q.full_score }} 分
                </el-tag>
              </div>
            </template>

            <div class="q-detail">
              <div class="q-row"><b>计算书内容：</b>{{ q.designer_input }}</div>
              <div v-if="q.expected_value" class="q-row"><b>标准要求：</b>{{ expectedText(q) }}</div>
              <div class="q-row"><b>AI 反馈：</b>{{ q.ai_feedback }}</div>
              <div v-if="q.reviewer_comment" class="q-row reviewer-comment">
                <b>校审人意见：</b>{{ q.reviewer_comment }}
              </div>
              <div v-if="q.final_score !== undefined" class="q-row">
                <b>最终得分：</b>{{ q.final_score }} 分
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>
      </el-card>
    </template>

    <EmptyState
      v-else
      title="暂无校验结果"
      description="稍后刷新，或返回重新提交计算书。"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { calcApi, type ReviewDetail } from '@/api/calc'
import EmptyState from '@/components/layout/EmptyState.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const review = ref<ReviewDetail | null>(null)
let pollTimer: ReturnType<typeof setTimeout> | null = null

const statusTitle = computed(() => {
  if (!review.value) return ''
  if (review.value.status === 'published') return '校审人已确认发布，以下为最终校验结论'
  if (review.value.status === 'pending_review') return 'AI 校验完成，等待校审人确认'
  return 'AI 正在校验中，请稍候...'
})

const statusAlertType = computed(() => {
  if (review.value?.status === 'published') return 'success'
  if (review.value?.status === 'pending_review') return 'warning'
  return 'info'
})

const TYPE_LABEL: Record<string, string> = {
  input_param: '设计输入',
  calc_process: '计算过程',
  formula_table: '公式与表格',
}
const typeLabel = (t: string) => TYPE_LABEL[t] ?? t

/** 标准取值：参数类存的是数值规格 JSON，展示成人能读的一句话 */
function formatSpec(spec: any) {
  return `${spec.label} = ${spec.value} ${spec.unit}`
}

function expectedText(item: any) {
  const raw = item?.expected_value
  if (!raw) return ''
  if (typeof raw !== 'string' || !/^[\[{]/.test(raw.trim())) return raw
  try {
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) return parsed.map(formatSpec).join('；')
    return formatSpec(parsed)
  } catch {
    return raw
  }
}

async function fetchReview() {
  try {
    const { data } = await calcApi.getSubmissionReview(route.params.submissionId as string)
    review.value = data
    // 已发布或有结果时停止轮询
    if (data.status === 'published' || data.pre_review_summary) {
      stopPoll()
    }
  } catch {
    stopPoll()
  } finally {
    loading.value = false
  }
}

function stopPoll() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
}

onMounted(() => {
  fetchReview()
  // 使用递归setTimeout替代setInterval，避免请求堆积
  const schedulePoll = () => {
    pollTimer = setTimeout(async () => {
      await fetchReview()
      // 只有在仍在处理中时才继续轮询
      if (review.value?.status !== 'published' && !review.value?.pre_review_summary) {
        schedulePoll()
      }
    }, 8_000) // 缩短到8秒，更快响应完成状态
  }
  schedulePoll()
})

onUnmounted(stopPoll)
</script>

<style scoped>
.calc-result {
  max-width: 1180px;
}

.loading-state {
  margin-top: 24px;
}

.score-card {
  padding: 12px 8px;
  text-align: center;
  background: #0b1220;
  border-color: #273449;
}

.score-card :deep(.el-card__body) {
  padding: 12px 8px;
}

.score-num {
  color: #fbbf24;
  font-family: var(--pa-mono);
  font-size: 38px;
  font-weight: 700;
  line-height: 1.1;
}

.score-full {
  color: #667085;
  font-size: 15px;
}

.score-label {
  margin-top: 5px;
  color: #98a2b3;
  font-size: 10px;
}

.weak-title {
  margin-bottom: 8px;
  color: var(--pa-ink);
  font-size: 12px;
  font-weight: 700;
}

.weak-tags {
  margin-bottom: 8px;
}

.weak-summary {
  color: var(--pa-text-soft);
  font-size: 11px;
  line-height: 1.65;
}

.q-title {
  display: flex;
  align-items: center;
}

.q-detail {
  padding: 8px 0;
}

.q-row {
  margin-bottom: 8px;
  color: var(--pa-text-soft);
  font-size: 12px;
  line-height: 1.7;
}

.reviewer-comment {
  padding: 7px 10px;
  color: var(--pa-primary-strong);
  background: #fdf3e3;
  border-left: 3px solid var(--pa-amber);
  border-radius: 0 7px 7px 0;
}
</style>
