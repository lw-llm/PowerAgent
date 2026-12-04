<template>
  <div class="review-report">
    <el-page-header @back="router.push('/review')" title="返回" content="设计文件校审报告" />

    <div v-if="loading" style="margin-top: 24px">
      <el-skeleton :rows="10" animated />
    </div>

    <template v-else-if="hasReport">
      <template v-if="review">
      <!-- 人工确认状态 -->
      <el-alert
        v-if="review?.status === 'pending_review'"
        type="warning"
        show-icon
        :closable="false"
        style="margin: 16px 0"
        title="AI 预审已完成，等待校审人确认"
        description="下面的分数与意见是 AI 预评，校审人确认后才是最终结论。"
      />
      <el-alert
        v-else-if="review?.status === 'published'"
        type="success"
        show-icon
        :closable="false"
        style="margin: 16px 0"
        :title="`校审人已确认（${review.reviewed_at ? review.reviewed_at.slice(0, 10) : '已发布'}）`"
        :description="review.reviewer_comment || '校审人未附加意见，按 AI 预审结论发布。'"
      />

      <!-- 综合得分 -->
      <el-card style="margin: 16px 0; text-align: center">
        <div class="total-score">{{ displayScore.toFixed(1) }}</div>
        <div class="total-label">
          {{ review?.status === 'published' ? '校审确认得分（满分 100）' : 'AI 预评分（满分 100）' }}
        </div>
        <div
          v-if="review?.status === 'published' && finalScores"
          class="ai-score-note"
        >
          AI 预评 {{ Number(finalScores.ai_weighted_score).toFixed(1) }} 分
          <span v-if="finalScores.action === 'modify'">· 校审人已调整</span>
        </div>
        <div class="total-comment" v-if="review.summary?.overall_comment">
          {{ review.summary.overall_comment }}
        </div>
      </el-card>

      <!-- 六维度评分 -->
      <el-row :gutter="16" style="margin-bottom: 16px">
        <el-col
          :span="8"
          v-for="dim in displayDims"
          :key="dim.key || dim.dimension"
          style="margin-bottom: 16px"
        >
          <DimensionScoreCard
            :dimension="dim.dimension"
            :score="dim.score"
            :weight="dim.weight"
            :issues="dim.issues"
            :suggestions="dim.suggestions"
          />
        </el-col>
      </el-row>

      <!-- 问题清单 -->
      <el-card v-if="review.issues?.length" style="margin-bottom: 16px">
        <template #header>问题清单（按优先级排序）</template>
        <el-table :data="review.issues" size="small">
          <el-table-column label="优先级" width="80">
            <template #default="{ row }">
              <el-tag :type="priorityType(row.priority)" size="small">{{ row.priority }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="dimension" label="维度" width="100" />
          <el-table-column prop="description" label="问题描述" />
          <el-table-column prop="location" label="问题定位" width="180" />
          <el-table-column prop="suggestion" label="修改建议" />
        </el-table>
      </el-card>

      <!-- 总结 -->
      <el-card v-if="review.summary">
        <template #header>综合建议</template>
        <el-row :gutter="16">
          <el-col :span="12">
            <div class="summary-section">
              <div class="summary-title">✅ 亮点</div>
              <ul>
                <li v-for="(h, i) in review.summary.highlights" :key="i">{{ h }}</li>
              </ul>
            </div>
          </el-col>
          <el-col :span="12">
            <div class="summary-section">
              <div class="summary-title">🔧 核心改进项</div>
              <ul>
                <li v-for="(c, i) in review.summary.core_improvements" :key="i">{{ c }}</li>
              </ul>
            </div>
          </el-col>
        </el-row>
        <div class="review-conclusion" v-if="review.summary.review_conclusion">
          <b>校审结论：</b>{{ review.summary.review_conclusion }}
        </div>
      </el-card>
      </template>
    </template>

    <el-card v-else-if="review?.status === 'processing'" style="margin-top: 16px; text-align: center">
      <el-icon class="is-loading" style="font-size: 32px; color: #1677ff"><Loading /></el-icon>
      <p>AI 正在校审中，请稍候...</p>
      <p style="color: #8c8c8c; font-size: 13px">通常需要 30-60 秒</p>
      <p v-if="transientError" style="color: #d46b08; font-size: 13px">{{ transientError }}</p>
    </el-card>

    <el-card v-else-if="review?.status === 'failed'" style="margin-top: 16px; text-align: center">
      <el-result icon="error" title="校审失败" :sub-title="review?.error_msg || '请重新上传设计文件'">
        <template #extra>
          <el-button type="primary" @click="router.push('/review')">重新上传</el-button>
        </template>
      </el-result>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Loading } from '@element-plus/icons-vue'
import { reviewApi, type ReviewDetail } from '@/api/review'
import DimensionScoreCard from '@/components/review/DimensionScoreCard.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const review = ref<ReviewDetail | null>(null)
const transientError = ref('')
let pollTimer: ReturnType<typeof setTimeout> | null = null
let mounted = false

const hasReport = computed(
  () =>
    (review.value?.status === 'pending_review' || review.value?.status === 'published') &&
    !!review.value?.dimension_scores,
)
const finalScores = computed(() => review.value?.final_scores || null)
const displayDims = computed(
  () => finalScores.value?.dimension_scores || review.value?.dimension_scores || [],
)
const displayScore = computed(
  () => finalScores.value?.weighted_score ?? review.value?.weighted_score ?? 0,
)

function priorityType(p: string) {
  if (p === 'high') return 'danger'
  if (p === 'medium') return 'warning'
  return 'info'
}

async function fetchReview() {
  if (!mounted) return
  try {
    const { data } = await reviewApi.getReview(route.params.reviewId as string)
    if (!mounted) return  // navigated away while request was in-flight
    transientError.value = ''
    review.value = data
    // processing 要轮询；pending_review 也继续轮询，校审人确认后能自动刷成终评
    if (data.status !== 'processing' && data.status !== 'pending_review') stopPoll()
  } catch {
    if (mounted) transientError.value = '服务短暂不可用，正在自动重试...'
  } finally {
    if (mounted) loading.value = false
  }
}

function stopPoll() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
}

onMounted(() => {
  mounted = true
  fetchReview()
  // 使用递归setTimeout替代setInterval，避免请求堆积
  // 同时减轻浏览器并发连接压力
  const schedulePoll = () => {
    if (!mounted) return
    pollTimer = setTimeout(async () => {
      await fetchReview()
      // 仅在未拿到终态时继续轮询（处理中/待确认的短暂请求失败也会继续）
      const s = review.value?.status
      if (mounted && (!review.value || s === 'processing' || s === 'pending_review')) {
        schedulePoll()
      }
    }, 5_000) // 5 秒一查，确认后能较快看到终评
  }
  schedulePoll()
})
onUnmounted(() => {
  mounted = false
  stopPoll()
})
</script>

<style scoped>
.review-report { max-width: 1100px; }
.total-score { font-size: 56px; font-weight: 700; color: #1677ff; line-height: 1; }
.total-label { font-size: 14px; color: #8c8c8c; margin: 4px 0 8px; }
.ai-score-note { font-size: 12px; color: #d46b08; margin-bottom: 6px; }
.total-comment { font-size: 14px; color: #595959; max-width: 600px; margin: 0 auto; }
.summary-section { margin-bottom: 12px; }
.summary-title { font-weight: 500; margin-bottom: 6px; }
.summary-section ul { padding-left: 20px; margin: 0; font-size: 14px; line-height: 1.8; }
.review-conclusion { margin-top: 12px; font-size: 14px; color: #595959; }
</style>
