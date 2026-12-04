<template>
  <div class="design-review">
    <el-card>
      <template #header>
        <span>设计文件 · 待复核</span>
        <el-button style="float: right" :icon="Refresh" circle size="small" @click="fetchList" />
      </template>

      <el-empty v-if="!loading && !list.length" description="暂无待确认的校审报告" />
      <el-table v-else :data="list" v-loading="loading" size="default">
        <el-table-column prop="designer_name" label="设计人" width="120" />
        <el-table-column prop="review_id" label="校审编号" width="240" show-overflow-tooltip />
        <el-table-column prop="created_at" label="提交时间" width="180" />
        <el-table-column label="AI 预评分" width="110">
          <template #default="{ row }">{{ Number(row.weighted_score).toFixed(1) }}</template>
        </el-table-column>
        <el-table-column label="问题" width="130">
          <template #default="{ row }">
            {{ row.issue_count }} 条
            <el-tag v-if="row.high_issue_count" type="danger" size="small" style="margin-left: 4px">
              高 {{ row.high_issue_count }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="review_conclusion" label="AI 结论" show-overflow-tooltip />
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button type="primary" text size="small" @click="open(row.review_id)">复核</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-drawer v-model="drawerVisible" title="校审确认" size="70%" direction="rtl" destroy-on-close>
      <div v-if="detail" class="drawer-body">
        <el-descriptions :column="4" border size="small" style="margin-bottom: 16px">
          <el-descriptions-item label="设计人">{{ detail.designer_name || '—' }}</el-descriptions-item>
          <el-descriptions-item label="AI 预评分">
            <b>{{ Number(detail.weighted_score || 0).toFixed(1) }}</b> / 100
          </el-descriptions-item>
          <el-descriptions-item label="问题数">{{ detail.issues?.length || 0 }}</el-descriptions-item>
          <el-descriptions-item label="改后加权">
            <b style="color: #1677ff">{{ weightedAfter.toFixed(1) }}</b> / 100
          </el-descriptions-item>
        </el-descriptions>

        <!-- 六维度：可改分 -->
        <el-card shadow="never" style="margin-bottom: 16px">
          <template #header>六维度评分（可直接改分）</template>
          <el-table :data="dims" size="small">
            <el-table-column prop="dimension" label="维度" width="140" />
            <el-table-column label="权重" width="80">
              <template #default="{ row }">{{ Math.round(row.weight * 100) }}%</template>
            </el-table-column>
            <el-table-column label="AI 分" width="90">
              <template #default="{ row }">{{ row.ai_score }}</template>
            </el-table-column>
            <el-table-column label="校审人核定" width="150">
              <template #default="{ row }">
                <el-input-number v-model="row.score" :min="0" :max="100" size="small" />
              </template>
            </el-table-column>
            <el-table-column label="调整说明">
              <template #default="{ row }">
                <el-input v-model="row.comment" size="small" placeholder="可不填" />
              </template>
            </el-table-column>
          </el-table>
        </el-card>

        <!-- 问题清单 -->
        <el-card shadow="never" style="margin-bottom: 16px">
          <template #header>问题清单（{{ detail.issues?.length || 0 }} 条）</template>
          <el-table :data="detail.issues || []" size="small" max-height="320">
            <el-table-column label="优先级" width="80">
              <template #default="{ row }">
                <el-tag :type="priorityType(row.priority)" size="small">{{ row.priority }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="dimension" label="维度" width="110" />
            <el-table-column prop="description" label="问题描述" />
            <el-table-column prop="location" label="定位" width="170" />
            <el-table-column prop="suggestion" label="建议" />
          </el-table>
        </el-card>

        <!-- AI 结论 -->
        <el-card v-if="detail.summary" shadow="never" style="margin-bottom: 16px">
          <template #header>AI 校审结论</template>
          <div class="conclusion">{{ detail.summary.review_conclusion }}</div>
          <div class="sub">{{ detail.summary.overall_comment }}</div>
        </el-card>

        <el-card shadow="never">
          <template #header>校审人意见</template>
          <el-input
            v-model="comment"
            type="textarea"
            :rows="3"
            placeholder="例如：已按意见修改第 4 章无功补偿容量，同意出版。"
          />
          <div class="actions">
            <el-button @click="drawerVisible = false">取消</el-button>
            <el-button type="success" :loading="submitting" @click="submit('approve')">
              按 AI 结论通过
            </el-button>
            <el-button type="primary" :loading="submitting" @click="submit('modify')">
              按修改分发布
            </el-button>
          </div>
        </el-card>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import {
  reviewApi,
  type PendingDesignReview,
  type ReviewDetail,
} from '@/api/review'

const loading = ref(false)
const list = ref<PendingDesignReview[]>([])
const drawerVisible = ref(false)
const detail = ref<ReviewDetail | null>(null)
const dims = ref<Array<{ key: string; dimension: string; weight: number; ai_score: number; score: number; comment: string }>>([])
const comment = ref('')
const submitting = ref(false)

const weightedAfter = computed(() =>
  dims.value.reduce((sum, d) => sum + Number(d.score || 0) * Number(d.weight || 0), 0),
)

function priorityType(p: string) {
  if (p === 'high') return 'danger'
  if (p === 'medium') return 'warning'
  return 'info'
}

async function fetchList() {
  loading.value = true
  try {
    const { data } = await reviewApi.listPending()
    list.value = data.items
  } catch {
    /* 拦截器已提示 */
  } finally {
    loading.value = false
  }
}

async function open(reviewId: string) {
  try {
    const { data } = await reviewApi.getReview(reviewId)
    detail.value = data
    comment.value = ''
    dims.value = (data.dimension_scores || []).map((d) => ({
      key: d.key || d.dimension,
      dimension: d.dimension,
      weight: d.weight,
      ai_score: d.score,
      score: d.score,
      comment: '',
    }))
    drawerVisible.value = true
  } catch {
    /* 拦截器已提示 */
  }
}

async function submit(action: 'approve' | 'modify') {
  if (!detail.value) return
  const changed = dims.value.filter((d) => d.score !== d.ai_score || d.comment.trim())
  if (action === 'modify' && !changed.length) {
    ElMessage.warning('没有改动；如果认同 AI 结论请点「按 AI 结论通过」')
    return
  }
  submitting.value = true
  try {
    await reviewApi.confirm(detail.value.review_id, {
      action,
      reviewer_comment: comment.value.trim(),
      modifications:
        action === 'modify'
          ? changed.map((d) => ({ key: d.key, score: d.score, comment: d.comment.trim() }))
          : [],
    })
    ElMessage.success(action === 'approve' ? '已确认发布' : '已按核定分发布')
    drawerVisible.value = false
    await fetchList()
  } catch {
    /* 拦截器已提示（状态已失效等） */
  } finally {
    submitting.value = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
.drawer-body { padding: 0 4px; }
.conclusion { font-size: 14px; color: #303133; font-weight: 500; }
.sub { font-size: 13px; color: #8c8c8c; margin-top: 6px; }
.actions { margin-top: 16px; text-align: right; }
</style>
