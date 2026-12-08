<template>
  <div class="exam-review pa-page">
    <PageHeader
      eyebrow="REVIEW / CALC"
      title="逐题复核，再签字"
      description="逐题复核 AI 预评分，改分与批注后确认发布，保留可审计的签审链路。"
    >
      <span class="pa-pill">待确认 {{ list.length }}</span>
      <span class="pa-pill">HITL 签审</span>
    </PageHeader>

    <div class="review-metrics">
      <div class="metric">
        <span>待确认提交</span>
        <b class="pa-mono">{{ list.length }}</b>
      </div>
      <div class="metric">
        <span>待确认题数</span>
        <b class="pa-mono">{{ pendingQuestionCount }}</b>
      </div>
      <div class="metric metric--dark">
        <span>签审原则</span>
        <b>逐题确认 · 留痕发布</b>
      </div>
    </div>

    <el-card class="list-card">
      <template #header>
        <span>待确认校验列表</span>
        <el-button :icon="Refresh" circle size="small" aria-label="刷新待确认列表" @click="fetchList" />
      </template>

      <el-table :data="list" v-loading="loading" size="default">
        <el-table-column prop="designer_name" label="设计人员" width="120" />
        <el-table-column prop="calc_title" label="计算书" />
        <el-table-column prop="submitted_at" label="提交时间" width="180" />
        <el-table-column label="AI 预评分" width="120">
          <template #default="{ row }">
            {{ row.pre_review?.total_score }} / {{ row.pre_review?.full_score }}
          </template>
        </el-table-column>
        <el-table-column label="待确认题数" width="100">
          <template #default="{ row }">
            <el-tag type="warning" size="small">{{ row.pre_review?.needs_review_count }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button type="primary" text size="small" @click="openReview(row.submission_id)">
              审阅
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 审阅抽屉 -->
    <el-drawer v-model="drawerVisible" title="校验确认" size="65%" direction="rtl" destroy-on-close>
      <div v-if="currentReview" class="review-drawer">

        <!-- 汇总信息 -->
        <el-descriptions :column="3" border size="small" style="margin-bottom: 16px">
          <el-descriptions-item label="AI 预评分">
            <b>{{ currentReview.pre_review_summary?.total_score }}</b>
            / {{ currentReview.pre_review_summary?.full_score }} 分
          </el-descriptions-item>
          <el-descriptions-item label="待确认题数">
            <el-tag type="warning" size="small">
              {{ currentReview.pre_review_summary?.by_question?.filter(q => q.needs_review).length }} 题
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="高频问题">
            <span v-if="!currentReview.issue_tags?.length" style="color:#999">—</span>
            <el-tag
              v-for="wp in currentReview.issue_tags?.slice(0, 3)"
              :key="wp.tag"
              type="danger"
              size="small"
              style="margin-right: 4px"
            >
              {{ wp.tag }}
            </el-tag>
          </el-descriptions-item>
        </el-descriptions>

        <!-- 逐题列表 -->
        <el-collapse v-model="expandedKeys">
          <el-collapse-item
            v-for="q in currentReview.pre_review_summary?.by_question"
            :key="q.item_id"
            :name="q.item_id"
          >
            <template #title>
              <div class="q-title-row">
                <span class="q-no">第 {{ q.item_no }} 条</span>
                <el-tag :type="typeTagType(q.item_type)" size="small" style="margin-left: 6px">
                  {{ typeLabel(q.item_type) }}
                </el-tag>
                <el-tag
                  :type="scoreChanged(q) ? 'danger' : (q.needs_review ? 'warning' : 'success')"
                  size="small"
                  style="margin-left: 6px"
                >
                  {{ scoreChanged(q) ? '已改分 ' + modifications[q.item_id]?.new_score : q.score }}
                  / {{ q.full_score }} 分
                  <span v-if="q.needs_review && !scoreChanged(q)">· 需确认</span>
                </el-tag>
              </div>
            </template>

            <div class="q-detail">
              <!-- 核查条目 -->
              <div v-if="q.content" class="q-section">
                <div class="q-label">核查条目</div>
                <div class="q-content">{{ q.content }}</div>
              </div>

              <!-- 设计人员填写值 & 期望值 -->
              <div class="q-row">
                <div class="q-col">
                  <div class="q-label">设计人员填写</div>
                  <div class="q-answer">{{ q.designer_input || '（未填写）' }}</div>
                </div>
                <div v-if="q.expected_value" class="q-col">
                  <div class="q-label">期望值 / 规范要求</div>
                  <div class="q-answer correct">{{ expectedText(q) }}</div>
                </div>
              </div>

              <!-- AI 反馈 -->
              <div class="q-section">
                <div class="q-label">AI 校验反馈</div>
                <div class="q-feedback">{{ q.ai_feedback }}</div>
              </div>

              <!-- 核查点（计算过程条目） -->
              <div v-if="q.check_results?.length" class="q-section">
                <div class="q-label">核查点明细</div>
                <div v-for="(pt, i) in q.check_results" :key="i" class="point-row">
                  <el-icon :color="pt.earned ? '#67c23a' : '#f56c6c'">
                    <component :is="pt.earned ? 'CircleCheck' : 'CircleClose'" />
                  </el-icon>
                  <span style="margin-left: 4px">{{ pt.criterion }}（{{ pt.criterion_score }}分）</span>
                  <span v-if="!pt.earned && pt.missing" style="color:#f56c6c; margin-left: 4px">— {{ pt.missing }}</span>
                </div>
              </div>

              <!-- 公式、表格与规范引用：五个角度的逐条评语 -->
              <div
                v-if="q.item_type === 'formula_table' && q.quality_feedback?.length"
                class="q-section"
              >
                <div class="q-label">公式与表格核查</div>
                <div v-for="(line, i) in q.quality_feedback" :key="i" class="q-feedback">
                  {{ line }}
                </div>
              </div>

              <!-- 校审人改分区 -->
              <div class="q-modify-row">
                <span class="q-label" style="min-width: 64px">校审人改分</span>
                <el-input-number
                  v-model="modifications[q.item_id].new_score"
                  :min="0"
                  :max="q.full_score"
                  size="small"
                  style="width: 110px"
                  @change="onScoreChange(q)"
                />
                <span style="font-size:12px; color:#909399; margin: 0 4px">/ {{ q.full_score }}</span>
                <el-input
                  v-model="modifications[q.item_id].comment"
                  placeholder="校审人批注（可选）"
                  size="small"
                  style="flex: 1; min-width: 180px; max-width: 320px"
                />
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>

        <!-- 操作栏 -->
        <div class="action-bar">
          <div style="font-size:13px; color:#606266">
            <span v-if="changedCount === 0">AI 校验结果未做修改，点击确认直接发布。</span>
            <span v-else>已修改 <b>{{ changedCount }}</b> 题分数，确认后以修改值为准发布。</span>
          </div>
          <div style="display:flex; gap:10px; margin-top:10px">
            <el-button @click="drawerVisible = false" :disabled="confirming">取消</el-button>
            <el-button type="primary" :loading="confirming" @click="confirmReview">
              {{ changedCount > 0 ? '修改后确认发布' : '确认发布' }}
            </el-button>
          </div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, CircleCheck, CircleClose } from '@element-plus/icons-vue'
import { calcApi, type PendingReviewItem, type ReviewDetail } from '@/api/calc'
import PageHeader from '@/components/layout/PageHeader.vue'

const loading = ref(false)
const list = ref<PendingReviewItem[]>([])
const pendingQuestionCount = computed(() =>
  list.value.reduce((sum, row) => sum + (row.pre_review?.needs_review_count || 0), 0),
)
const drawerVisible = ref(false)
const currentReview = ref<ReviewDetail | null>(null)
const confirming = ref(false)
const expandedKeys = ref<string[]>([])

// 每题：{ new_score, comment }，初始化为 AI 分数
const modifications = reactive<Record<string, { new_score: number; comment: string }>>({})

// 统计被修改的条目数（与 AI 判定不同的）
const changedCount = computed(() => {
  if (!currentReview.value) return 0
  return currentReview.value.pre_review_summary.by_question.filter(q => scoreChanged(q)).length
})

function scoreChanged(q: { item_id: string; score: number }) {
  const mod = modifications[q.item_id]
  return mod !== undefined && mod.new_score !== q.score
}

function onScoreChange(q: { item_id: string; score: number }) {
  // 触发 changedCount 重计算（reactive 已自动处理，此处留作扩展点）
}

function typeLabel(type: string) {
  const map: Record<string, string> = {
    input_param:   '设计输入',
    calc_process:  '计算过程',
    formula_table: '公式与表格',
  }
  return map[type] ?? type
}

function formatSpec(spec: any) {
  return `${spec.label} = ${spec.value} ${spec.unit}`
}

function expectedText(q: any) {
  const raw = q?.expected_value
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

function typeTagType(type: string) {
  const map: Record<string, string> = {
    input_param:   'success',
    calc_process:  '',
    formula_table: 'warning',
  }
  return (map[type] ?? '') as '' | 'success' | 'warning' | 'danger' | 'info'
}

async function fetchList() {
  loading.value = true
  try {
    const { data } = await calcApi.getPendingReviews()
    list.value = data.items
  } finally {
    loading.value = false
  }
}

async function openReview(submissionId: string) {
  const { data } = await calcApi.getSubmissionReviewer(submissionId)
  currentReview.value = data

  // 初始化改分表：默认使用 AI 分数
  for (const q of data.pre_review_summary?.by_question ?? []) {
    modifications[q.item_id] = { new_score: q.score, comment: '' }
  }

  // 自动展开需人工确认的条目
  expandedKeys.value = (data.pre_review_summary?.by_question ?? [])
    .filter(q => q.needs_review)
    .map(q => q.item_id)

  drawerVisible.value = true
}

async function confirmReview() {
  if (!currentReview.value) return
  confirming.value = true
  try {
    const questions = currentReview.value.pre_review_summary.by_question ?? []

    // 只提交实际改动的条目
    const changedMods = questions
      .filter(q => scoreChanged(q))
      .map(q => ({
        item_id: q.item_id,
        new_score:   modifications[q.item_id].new_score,
        comment:     modifications[q.item_id].comment || undefined,
      }))

    const action = changedMods.length > 0 ? 'modify' : 'approve'

    await calcApi.confirmReview(currentReview.value.submission_id, {
      action,
      modifications: changedMods,
    })

    ElMessage.success('校验结果已发布')
    drawerVisible.value = false
    fetchList()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail ?? '发布失败，请重试')
  } finally {
    confirming.value = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
.exam-review { max-width: 1180px; }

.review-metrics {
  display: grid;
  grid-template-columns: 1fr 1fr 1.5fr;
  gap: 12px;
  margin-bottom: 16px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 15px 17px;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: 12px;
  box-shadow: var(--pa-shadow);
}

.metric span {
  color: var(--pa-muted);
  font-size: 10px;
}

.metric b {
  color: var(--pa-ink);
  font-size: 24px;
  font-weight: 700;
  line-height: 1.1;
}

.metric--dark {
  background: #0b1220;
  border-color: #273449;
}

.metric--dark span {
  color: #98a2b3;
}

.metric--dark b {
  color: #fbbf24;
  font-size: 14px;
}

.list-card :deep(.el-card__header) {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

@media (max-width: 760px) {
  .review-metrics {
    grid-template-columns: 1fr 1fr;
  }

  .metric--dark {
    grid-column: 1 / -1;
  }
}

.q-title-row {
  display: flex;
  align-items: center;
  gap: 0;
}
.q-no { font-weight: 600; }

.q-detail {
  padding: 4px 0 8px 0;
  font-size: 14px;
  line-height: 1.8;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.q-section { display: flex; flex-direction: column; gap: 2px; }

.q-row {
  display: flex;
  gap: 24px;
}
.q-col { flex: 1; display: flex; flex-direction: column; gap: 2px; }

.q-label {
  font-size: 10px;
  color: var(--pa-muted);
  font-weight: 650;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.q-content {
  background: #fbf8f1;
  border: 1px solid var(--pa-line);
  border-radius: 7px;
  padding: 6px 10px;
  white-space: pre-wrap;
  word-break: break-all;
}

.q-answer {
  background: #fbf8f1;
  border: 1px solid var(--pa-line);
  border-radius: 7px;
  padding: 6px 10px;
  white-space: pre-wrap;
  word-break: break-all;
  min-height: 32px;
}
.q-answer.correct {
  background: #f0f9eb;
  color: #529b2e;
}

.q-feedback {
  color: #606266;
  padding: 4px 0;
  white-space: pre-wrap;
}

.point-row {
  display: flex;
  align-items: center;
  font-size: 13px;
  padding: 2px 0;
}

.q-modify-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  background: #fafafa;
  border-radius: 4px;
  border: 1px solid #e4e7ed;
}

.action-bar {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid #e4e7ed;
}
</style>
