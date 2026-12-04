<template>
  <div class="design-upload">
    <el-card>
      <template #header><span>📄 上传设计文件</span></template>

      <div class="file-picker">
        <el-button type="default" :icon="UploadFilled" @click="triggerFilePicker">
          点击选择 PDF / Word 文件
        </el-button>
        <input
          ref="fileInputRef"
          type="file"
          accept=".pdf,.docx"
          style="display: none"
          @change="handleFileChange"
        />
        <span v-if="selectedFile" class="file-name">{{ selectedFile.name }}</span>
        <el-button v-if="selectedFile" text type="danger" size="small" @click="clearFile">
          移除
        </el-button>
      </div>
      <div class="upload-tip">支持 PDF / Word（.docx），最大 20MB；.doc 请先另存为 .docx</div>

      <el-button
        type="primary"
        :loading="loading"
        :disabled="!selectedFile"
        style="margin-top: 16px"
        @click="handleUpload"
      >
        开始校审
      </el-button>
    </el-card>

    <!-- 历史记录 -->
    <el-card style="margin-top: 16px">
      <template #header>
        <span>历史校审记录</span>
        <el-button style="float: right" :icon="Refresh" circle size="small" @click="fetchHistory" />
      </template>
      <el-empty v-if="!history.length" description="暂无记录" />
      <el-table v-else :data="history" size="small">
        <el-table-column prop="review_id" label="校审编号" width="220" />
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="状态" width="130">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="AI 预评分" width="110">
          <template #default="{ row }">
            <span v-if="row.weighted_score !== undefined">{{ Number(row.weighted_score).toFixed(1) }}</span>
            <span v-else style="color: #999">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <el-button text type="primary" size="small" @click="router.push(`/review/${row.review_id}`)">
              查看报告
            </el-button>
            <el-button text type="danger" size="small" @click="handleDelete(row.review_id)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { UploadFilled, Refresh } from '@element-plus/icons-vue'
import { reviewApi, type ReviewListItem } from '@/api/review'

const router = useRouter()
const loading = ref(false)
const selectedFile = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const history = ref<ReviewListItem[]>([])

function statusType(status: string) {
  if (status === 'published') return 'success'
  if (status === 'pending_review') return 'warning'
  if (status === 'failed') return 'danger'
  return 'info'
}

function statusLabel(status: string) {
  if (status === 'published') return '校审人已确认'
  if (status === 'pending_review') return '待校审人确认'
  if (status === 'processing') return '校审中'
  if (status === 'failed') return '失败'
  return status
}

function triggerFilePicker() {
  fileInputRef.value?.click()
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (!file) {
    selectedFile.value = null
    return
  }
  const name = file.name.toLowerCase()
  if (!name.endsWith('.pdf') && !name.endsWith('.docx')) {
    ElMessage.error('仅支持 PDF 或 Word（.docx）；.doc 请先另存为 .docx')
    input.value = ''
    selectedFile.value = null
    return
  }
  if (file.size > 20 * 1024 * 1024) {
    ElMessage.error('文件超过 20MB 限制')
    input.value = ''
    selectedFile.value = null
    return
  }
  selectedFile.value = file
}

function clearFile() {
  selectedFile.value = null
  if (fileInputRef.value) fileInputRef.value.value = ''
}

async function handleUpload() {
  if (!selectedFile.value) return
  loading.value = true
  try {
    const { data } = await reviewApi.upload(selectedFile.value)
    ElMessage.success('上传成功，AI 正在校审中...')
    router.push(`/review/${data.review_id}`)
  } finally {
    loading.value = false
  }
}

async function handleDelete(reviewId: string) {
  try {
    await reviewApi.deleteReview(reviewId)
    history.value = history.value.filter(r => r.review_id !== reviewId)
    ElMessage.success('已删除')
  } catch { /* error handled by client interceptor */ }
}

async function fetchHistory() {
  try {
    const { data } = await reviewApi.listReviews()
    history.value = data.items
  } catch { /* ignore */ }
}

onMounted(fetchHistory)
</script>

<style scoped>
.design-upload { max-width: 800px; }
.file-picker { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.file-name { font-size: 13px; color: #595959; max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.upload-tip { font-size: 12px; color: #8c8c8c; margin-top: 8px; }
</style>
