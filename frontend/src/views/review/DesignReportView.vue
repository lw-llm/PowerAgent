<template>
  <div class="review-report pa-page">
    <el-page-header @back="router.push('/review')" title="返回" content="校审报告详情" />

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
      <section class="score-hero pa-panel">
        <div
          class="score-ring score-ring--hero"
          :style="{ '--score': displayScore, '--tone': scoreTone }"
        >
          <div class="score-ring__inner">
            <span class="total-score pa-mono">{{ displayScore.toFixed(1) }}</span>
          </div>
        </div>

        <div class="score-copy">
          <div class="pa-eyebrow">OVERALL SCORE</div>
          <div class="total-label">
            {{ review?.status === 'published' ? '校审确认得分' : 'AI 预评分' }}
            <span>· 满分 100</span>
          </div>
          <div class="total-comment" v-if="review.summary?.overall_comment">
            {{ review.summary.overall_comment }}
          </div>
          <div
            v-if="review?.status === 'published' && finalScores"
            class="ai-score-note"
          >
            AI 预评 {{ Number(finalScores.ai_weighted_score).toFixed(1) }} 分
            <span v-if="finalScores.action === 'modify'">· 校审人已调整</span>
          </div>
        </div>

        <div class="score-side">
          <div class="score-side__item">
            <b class="pa-mono">{{ displayDims.length }}</b>
            <small>校审维度</small>
          </div>
          <div class="score-side__item">
            <b class="pa-mono">{{ review.issues?.length || 0 }}</b>
            <small>问题条目</small>
          </div>
          <div class="score-side__item">
            <b>{{ review.summary?.review_conclusion ? '已生成' : '—' }}</b>
            <small>校审结论</small>
          </div>
        </div>
      </section>

      <!-- 六维度评分 -->
      <div class="dimension-grid">
        <DimensionScoreCard
          v-for="dim in displayDims"
          :key="dim.key || dim.dimension"
          :dimension="dim.dimension"
          :score="dim.score"
          :weight="dim.weight"
          :issues="dim.issues"
          :suggestions="dim.suggestions"
        />
      </div>

      <!-- 问题清单 -->
      <el-card v-if="review.issues?.length" class="issues-card" style="margin-bottom: 16px">
        <template #header>问题清单（按优先级排序）</template>
        <el-table class="issue-table" :data="review.issues" size="small">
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

        <div class="issue-cards">
          <div v-for="(issue, i) in review.issues" :key="i" class="issue-card">
            <div class="issue-card__head">
              <el-tag :type="priorityType(issue.priority)" size="small">{{ issue.priority }}</el-tag>
              <span>{{ issue.dimension }}</span>
            </div>
            <p class="issue-card__desc">{{ issue.description }}</p>
            <p class="issue-card__meta"><b>定位</b>{{ issue.location || '—' }}</p>
            <p class="issue-card__meta"><b>建议</b>{{ issue.suggestion || '—' }}</p>
          </div>
        </div>
      </el-card>

      <!-- 总结 -->
      <el-card v-if="review.summary">
        <template #header>综合建议</template>
        <div class="summary-grid">
          <div class="summary-section">
            <div class="summary-title"><span class="summary-dot summary-dot--good" />亮点</div>
            <ul>
              <li v-for="(h, i) in review.summary.highlights" :key="i">{{ h }}</li>
            </ul>
          </div>
          <div class="summary-section">
            <div class="summary-title"><span class="summary-dot summary-dot--fix" />核心改进项</div>
            <ul>
              <li v-for="(c, i) in review.summary.core_improvements" :key="i">{{ c }}</li>
            </ul>
          </div>
        </div>
        <div class="review-conclusion" v-if="review.summary.review_conclusion">
          <b>校审结论：</b>{{ review.summary.review_conclusion }}
        </div>
      </el-card>
      </template>
    </template>

    <el-card v-else-if="review?.status === 'processing'" style="margin-top: 16px; text-align: center">
      <el-icon class="is-loading processing-icon"><Loading /></el-icon>
      <p class="processing-title">AI 正在校审中，请稍候</p>
      <p class="processing-note">通常需要 30–150 秒，长文档会更久</p>
      <p v-if="transientError" class="processing-error">{{ transientError }}</p>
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
const scoreTone = computed(() => {
  const score = displayScore.value
  if (score >= 80) return '#0f766e'
  if (score >= 60) return '#b45309'
  return '#b91c1c'
})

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
.review-report {
  max-width: 1180px;
}

.score-hero {
  display: flex;
  align-items: center;
  gap: 26px;
  margin: 16px 0;
  padding: 24px 26px;
}

.score-ring {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 110px;
  height: 110px;
  flex-shrink: 0;
  background: conic-gradient(var(--tone) calc(var(--score) * 1%), #ece4d5 0);
  border-radius: 50%;
}

.score-ring__inner {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  width: 90px;
  height: 90px;
  background: var(--pa-card);
  border-radius: 50%;
}

.total-score {
  color: var(--tone);
  font-size: 34px;
  font-weight: 700;
  line-height: 1;
}


.score-copy {
  flex: 1;
  min-width: 0;
}

.total-label {
  margin: 5px 0 8px;
  color: var(--pa-ink);
  font-size: 17px;
  font-weight: 750;
}

.total-label span {
  color: var(--pa-muted);
  font-size: 11px;
  font-weight: 500;
}

.total-comment {
  max-width: 620px;
  color: var(--pa-text-soft);
  font-size: 12px;
  line-height: 1.75;
}

.ai-score-note {
  margin-top: 7px;
  color: var(--pa-primary-strong);
  font-size: 10px;
}

.score-side {
  display: flex;
  flex-shrink: 0;
  gap: 20px;
  padding-left: 24px;
  border-left: 1px solid var(--pa-line);
}

.score-side__item {
  display: flex;
  flex-direction: column;
  min-width: 62px;
  gap: 3px;
}

.score-side__item b {
  color: var(--pa-ink);
  font-size: 18px;
  font-weight: 700;
}

.score-side__item small {
  color: var(--pa-muted);
  font-size: 9px;
}

.dimension-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.issue-cards {
  display: none;
}

.issue-card {
  padding: 13px 0;
  border-top: 1px solid var(--pa-line);
}

.issue-card:first-child {
  border-top: 0;
}

.issue-card__head {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--pa-ink);
  font-size: 11px;
  font-weight: 650;
}

.issue-card__desc {
  margin: 8px 0;
  color: var(--pa-ink);
  font-size: 12px;
  line-height: 1.65;
}

.issue-card__meta {
  display: flex;
  gap: 7px;
  margin: 5px 0 0;
  color: var(--pa-muted);
  font-size: 10px;
  line-height: 1.6;
}

.issue-card__meta b {
  flex-shrink: 0;
  color: var(--pa-primary-strong);
  font-weight: 650;
}

.summary-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
}

.summary-section {
  margin-bottom: 12px;
}

.summary-title {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 7px;
  color: var(--pa-ink);
  font-size: 13px;
  font-weight: 700;
}

.summary-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.summary-dot--good {
  background: var(--pa-teal);
  box-shadow: 0 0 0 4px rgba(15, 118, 110, 0.1);
}

.summary-dot--fix {
  background: var(--pa-amber);
  box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.12);
}

.summary-section ul {
  padding-left: 18px;
  margin: 0;
  color: var(--pa-text-soft);
  font-size: 12px;
  line-height: 1.8;
}

.review-conclusion {
  margin-top: 12px;
  padding: 11px 13px;
  color: var(--pa-text-soft);
  font-size: 12px;
  line-height: 1.7;
  background: #fbf7ee;
  border-left: 3px solid var(--pa-amber);
  border-radius: 0 8px 8px 0;
}

.processing-icon {
  color: var(--pa-primary);
  font-size: 32px;
}

.processing-title {
  margin: 12px 0 4px;
  color: var(--pa-ink);
  font-size: 15px;
  font-weight: 700;
}

.processing-note {
  margin: 0;
  color: var(--pa-muted);
  font-size: 11px;
}

.processing-error {
  margin: 8px 0 0;
  color: var(--pa-primary-strong);
  font-size: 11px;
}

@media (max-width: 980px) {
  .score-hero {
    align-items: flex-start;
    flex-wrap: wrap;
    gap: 18px;
  }

  .score-side {
    width: 100%;
    padding-top: 14px;
    padding-left: 0;
    border-top: 1px solid var(--pa-line);
    border-left: 0;
  }

  .dimension-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .issue-table {
    display: none;
  }

  .issue-cards {
    display: block;
  }

  .summary-grid {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}

@media (max-width: 620px) {
  .score-ring {
    width: 92px;
    height: 92px;
  }

  .score-ring__inner {
    width: 74px;
    height: 74px;
  }

  .total-score {
    font-size: 29px;
    line-height: 74px;
  }

  .score-side {
    gap: 15px;
  }

  .dimension-grid {
    grid-template-columns: 1fr;
  }
}
</style>
