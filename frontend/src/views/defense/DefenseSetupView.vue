<template>
  <div class="defense-setup pa-page">
    <PageHeader
      eyebrow="DEFENSE / 01"
      title="先练一遍，再上答辩"
      description="技术基础 + 方案深挖双线追问，按阶段推进，结束后生成五维答辩报告。"
    >
      <span class="pa-pill">双线追问</span>
      <span class="pa-pill">五维报告</span>
    </PageHeader>

    <div class="setup-grid">
      <el-card class="setup-card">
        <template #header>
          <span>开始一场答辩</span>
        </template>

        <el-form :model="form" label-width="120px">
          <el-form-item label="答辩专业方向">
            <el-select
              v-model="form.specialty"
              placeholder="选择你的专业方向"
              filterable
              allow-create
              style="width: 100%"
            >
              <el-option
                v-for="s in specialtyOptions"
                :key="s"
                :label="s"
                :value="s"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="关联设计文件">
            <el-select
              v-model="form.designReviewId"
              placeholder="可选：关联已校审文件，用于方案深挖"
              clearable
              style="width: 100%"
            >
              <el-option
                v-for="r in designHistory"
                :key="r.review_id"
                :label="`${r.review_id.slice(0, 8)}... (${r.created_at})`"
                :value="r.review_id"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button
              type="primary"
              size="large"
              :loading="loading"
              :disabled="!form.specialty.trim()"
              @click="startDefense"
            >
              开始答辩
              <span class="btn-arrow">→</span>
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <aside class="setup-aside">
        <div class="setup-note setup-note--dark">
          <div class="pa-eyebrow">HOW IT WORKS</div>
          <h3>不是题库，<br />是连续追问。</h3>
          <p>从技术基础到项目细节，面试官会顺着你的回答继续往下问，直到把问题问透。</p>
          <div class="setup-stages">
            <span>热身</span><i>→</i><span>技术基础</span><i>→</i><span>项目深挖</span><i>→</i><span>总结</span>
          </div>
        </div>

        <div class="setup-note">
          <div class="pa-eyebrow">5 DIMENSIONS</div>
          <h3>答辩报告看什么</h3>
          <ul class="setup-list">
            <li>技术基础扎实度</li>
            <li>方案理解深度</li>
            <li>问题分析逻辑</li>
            <li>表达与沟通</li>
            <li>下一步补强建议</li>
          </ul>
        </div>
      </aside>
    </div>

    <!-- 历史答辩记录 -->
    <el-card class="history-card">
      <template #header>
        <span>历史答辩记录</span>
        <el-button :icon="Refresh" circle size="small" aria-label="刷新答辩记录" @click="fetchHistory" />
      </template>
      <EmptyState
        v-if="!history.length"
        title="还没有答辩记录"
        description="选择专业方向，开始一场连续追问的答辩陪练。"
      />
      <el-table v-else :data="history" size="default" style="width: 100%">
        <el-table-column prop="specialty" label="目标专业方向" />
        <el-table-column label="综合得分" width="110">
          <template #default="{ row }">
            <span v-if="row.overall_score" class="score-cell pa-mono">{{ row.overall_score }}</span>
            <el-tag v-else type="info" size="small">进行中</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'finished' ? 'success' : 'warning'" size="small">
              {{ row.status === 'finished' ? '已完成' : '进行中' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button
              text
              type="primary"
              size="small"
              @click="router.push(`/defense/${row.session_id}`)"
            >
              {{ row.status === 'finished' ? '查看报告' : '继续' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'
import { defenseApi, type SessionListItem } from '@/api/defense'
import { reviewApi, type ReviewListItem } from '@/api/review'
import PageHeader from '@/components/layout/PageHeader.vue'
import EmptyState from '@/components/layout/EmptyState.vue'

const router = useRouter()
const loading = ref(false)
const form = reactive({ specialty: '', designReviewId: '' })
// 与后端题库 specialty 取值对齐，可自定义输入
const specialtyOptions = [
  '电气一次（变电）',
  '电气二次',
  '继电保护',
  '输电线路',
  '新能源（光伏/风电）',
  '储能电站',
  '总图与土建',
]
const history = ref<SessionListItem[]>([])
const designHistory = ref<ReviewListItem[]>([])

async function startDefense() {
  if (!form.specialty.trim()) return
  loading.value = true
  try {
    const { data } = await defenseApi.startSession({
      specialty: form.specialty,
      design_review_id: form.designReviewId || null,
    })
    router.push({ path: `/defense/${data.session_id}`, state: { openingMessage: data.message } })
  } finally {
    loading.value = false
  }
}

async function fetchHistory() {
  try {
    const { data } = await defenseApi.listSessions()
    history.value = data.items
  } catch { /* ignore */ }
}

onMounted(async () => {
  fetchHistory()
  try {
    const { data } = await reviewApi.listReviews()
    designHistory.value = data.items.filter(r => r.status === 'done')
  } catch { /* ignore */ }
})
</script>

<style scoped>
.defense-setup {
  max-width: 1180px;
}

.setup-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 330px;
  align-items: start;
  gap: 18px;
}

.setup-card {
  max-width: 780px;
}

.setup-card :deep(.el-form) {
  max-width: 620px;
  padding: 6px 0 2px;
}

.btn-arrow {
  margin-left: 7px;
  font-family: var(--pa-mono);
  font-size: 14px;
}

.setup-aside {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.setup-note {
  padding: 20px;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: var(--pa-radius);
  box-shadow: var(--pa-shadow);
}

.setup-note--dark {
  position: relative;
  overflow: hidden;
  color: #f8fafc;
  background-color: #0b1220;
  background-image:
    radial-gradient(circle at 100% 0%, rgba(245, 158, 11, 0.18), transparent 32%),
    linear-gradient(rgba(148, 163, 184, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.055) 1px, transparent 1px);
  background-size: auto, 30px 30px, 30px 30px;
  border-color: #273449;
}

.setup-note--dark .pa-eyebrow {
  color: #fbbf24;
}

.setup-note h3 {
  margin: 9px 0 10px;
  color: var(--pa-ink);
  font-size: 19px;
  font-weight: 800;
  letter-spacing: -0.03em;
  line-height: 1.35;
}

.setup-note--dark h3 {
  color: #f8fafc;
}

.setup-note p {
  margin: 0;
  color: var(--pa-muted);
  font-size: 11px;
  line-height: 1.75;
}

.setup-note--dark p {
  color: #98a2b3;
}

.setup-stages {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 17px;
}

.setup-stages span {
  padding: 4px 7px;
  color: #d0d5dd;
  font-size: 9px;
  background: rgba(255, 255, 255, 0.055);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 6px;
}

.setup-stages i {
  color: #d97706;
  font-family: var(--pa-mono);
  font-size: 9px;
  font-style: normal;
}

.setup-list {
  padding: 0;
  margin: 13px 0 0;
  list-style: none;
}

.setup-list li {
  position: relative;
  padding: 8px 0 8px 14px;
  color: var(--pa-text-soft);
  font-size: 11px;
  border-top: 1px solid var(--pa-line);
}

.setup-list li::before {
  position: absolute;
  top: 14px;
  left: 0;
  width: 5px;
  height: 5px;
  content: "";
  background: var(--pa-amber);
  border-radius: 50%;
}

.history-card {
  margin-top: 18px;
}

.score-cell {
  color: var(--pa-primary-strong);
  font-size: 13px;
  font-weight: 700;
}

@media (max-width: 960px) {
  .setup-grid {
    grid-template-columns: 1fr;
  }

  .setup-card {
    max-width: none;
  }

  .setup-aside {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
}

@media (max-width: 640px) {
  .setup-aside {
    grid-template-columns: 1fr;
  }

  .setup-card :deep(.el-form-item) {
    display: block;
  }

  .setup-card :deep(.el-form-item__label) {
    width: auto !important;
    padding: 0 0 6px;
    justify-content: flex-start;
  }

  .setup-card :deep(.el-form-item__content) {
    margin-left: 0 !important;
  }
}
</style>
