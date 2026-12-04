<template>
  <div class="defense-setup">
    <el-card style="max-width: 560px">
      <template #header><span>🎤 开始技术答辩陪练</span></template>

      <el-form :model="form" label-width="110px">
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
        <el-form-item label="关联设计文件（可选）">
          <el-select
            v-model="form.designReviewId"
            placeholder="选择已校审的设计文件（可选，用于方案深挖）"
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
            :loading="loading"
            :disabled="!form.specialty.trim()"
            @click="startDefense"
          >
            开始答辩
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 历史答辩记录 -->
    <el-card style="margin-top: 16px; max-width: 800px">
      <template #header>
        <span>历史答辩记录</span>
        <el-button style="float: right" :icon="Refresh" circle size="small" @click="fetchHistory" />
      </template>
      <el-empty v-if="!history.length" description="暂无记录" />
      <el-table v-else :data="history" size="small">
        <el-table-column prop="specialty" label="目标专业方向" />
        <el-table-column label="综合得分" width="100">
          <template #default="{ row }">
            <span v-if="row.overall_score">{{ row.overall_score }}</span>
            <el-tag v-else type="info" size="small">进行中</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 'finished' ? 'success' : 'warning'" size="small">
              {{ row.status === 'finished' ? '已完成' : '进行中' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button
              text type="primary" size="small"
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
.defense-setup { max-width: 800px; }
</style>
