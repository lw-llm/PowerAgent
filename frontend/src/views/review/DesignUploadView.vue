<template>
  <div class="design-upload pa-page">
    <PageHeader
      eyebrow="REVIEW / 01"
      title="把设计文件交给 AI 预审"
      description="上传 PDF 或 Word，AI 按六个维度做预审，逐条给出定位与修改建议，校审人确认后发布。"
    >
      <span class="pa-pill">PDF / DOCX</span>
      <span class="pa-pill">≤ 20MB</span>
      <span class="pa-pill">30–150 秒</span>
    </PageHeader>

    <div class="upload-layout">
      <el-card class="upload-card">
        <div
          class="upload-zone"
          :class="{ 'upload-zone--ready': !!selectedFile }"
          role="button"
          tabindex="0"
          @click="triggerFilePicker"
          @keydown.enter="triggerFilePicker"
          @dragover.prevent
          @drop.prevent="handleDrop"
        >
          <input
            ref="fileInputRef"
            type="file"
            accept=".pdf,.docx"
            style="display: none"
            @change="handleFileChange"
          />

          <template v-if="selectedFile">
            <div class="upload-badge upload-badge--ready">
              <el-icon><Document /></el-icon>
            </div>
            <h3 class="upload-title">{{ selectedFile.name }}</h3>
            <p class="upload-desc">{{ formatSize(selectedFile.size) }} · 文件已就绪</p>
            <el-button text type="danger" size="small" @click.stop="clearFile">移除文件</el-button>
          </template>

          <template v-else>
            <div class="upload-badge">
              <el-icon><UploadFilled /></el-icon>
            </div>
            <h3 class="upload-title">把设计文件拖到这里</h3>
            <p class="upload-desc">或点击选择 PDF / Word 文件</p>
            <span class="upload-note">最大 20MB · .doc 请先另存为 .docx</span>
          </template>
        </div>

        <div class="upload-actions">
          <div class="upload-chain">
            <span>解析全文</span>
            <i>→</i>
            <span>六维预审</span>
            <i>→</i>
            <span>人工签审</span>
          </div>
          <el-button
            type="primary"
            size="large"
            :loading="loading"
            :disabled="!selectedFile"
            @click="handleUpload"
          >
            {{ loading ? '正在提交…' : '开始校审' }}
            <el-icon v-if="!loading" class="btn-icon"><ArrowRight /></el-icon>
          </el-button>
        </div>
      </el-card>

      <aside class="upload-aside">
        <div class="aside-card">
          <div class="pa-eyebrow">WHAT YOU GET</div>
          <h3>一份能直接改的报告</h3>
          <ul class="aside-list">
            <li>六维评分与权重</li>
            <li>逐条问题定位</li>
            <li>规范依据与修改建议</li>
            <li>校审人确认后发布</li>
          </ul>
        </div>
        <div class="aside-card aside-card--dark">
          <span class="aside-number pa-mono">06</span>
          <div>
            <b>个校审维度</b>
            <small>规范·自洽·设备·图文·可施工·完整性</small>
          </div>
        </div>
      </aside>
    </div>

    <el-card class="history-card">
      <template #header>
        <span>历史校审记录</span>
        <el-button :icon="Refresh" circle size="small" aria-label="刷新历史记录" @click="fetchHistory" />
      </template>

      <EmptyState
        v-if="!history.length"
        title="还没有校审记录"
        description="上传第一份 PDF / DOCX 设计文件，AI 会按六个维度给出预审报告。"
      />
      <el-table v-else :data="history" size="default" style="width: 100%">
        <el-table-column prop="review_id" label="校审编号" min-width="220" show-overflow-tooltip />
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="状态" width="140">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="AI 预评分" width="110">
          <template #default="{ row }">
            <span v-if="row.weighted_score !== undefined" class="score-cell pa-mono">
              {{ Number(row.weighted_score).toFixed(1) }}
            </span>
            <span v-else class="pa-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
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
import { ArrowRight, Document, Refresh, UploadFilled } from '@element-plus/icons-vue'
import { reviewApi, type ReviewListItem } from '@/api/review'
import PageHeader from '@/components/layout/PageHeader.vue'
import EmptyState from '@/components/layout/EmptyState.vue'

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

function formatSize(size: number) {
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function triggerFilePicker() {
  fileInputRef.value?.click()
}

function acceptFile(file: File) {
  const name = file.name.toLowerCase()
  if (!name.endsWith('.pdf') && !name.endsWith('.docx')) {
    ElMessage.error('仅支持 PDF 或 Word（.docx）；.doc 请先另存为 .docx')
    return false
  }
  if (file.size > 20 * 1024 * 1024) {
    ElMessage.error('文件超过 20MB 限制')
    return false
  }
  selectedFile.value = file
  return true
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (!file) {
    selectedFile.value = null
    return
  }
  if (!acceptFile(file)) {
    input.value = ''
  }
}

function handleDrop(event: DragEvent) {
  const file = event.dataTransfer?.files?.[0]
  if (!file) return
  if (acceptFile(file) && fileInputRef.value) {
    // 让后续点击移除/重新选择时输入框状态一致
    fileInputRef.value.value = ''
  }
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
.design-upload {
  max-width: 1180px;
}

.upload-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 292px;
  gap: 18px;
}

.upload-card {
  padding: 0;
}

.upload-card :deep(.el-card__body) {
  padding: 18px;
}

.upload-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 290px;
  padding: 34px 24px;
  text-align: center;
  cursor: pointer;
  background:
    linear-gradient(rgba(180, 83, 9, 0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(180, 83, 9, 0.035) 1px, transparent 1px),
    #fbf7ee;
  background-size: 24px 24px, 24px 24px, auto;
  border: 1px dashed #d4c3aa;
  border-radius: 14px;
  transition: background-color 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}

.upload-zone:hover,
.upload-zone:focus-visible {
  background-color: #fdf3e3;
  border-color: var(--pa-primary);
  box-shadow: inset 0 0 0 1px rgba(180, 83, 9, 0.08);
  outline: none;
}

.upload-zone--ready {
  background: #fffdf8;
  border-style: solid;
  border-color: #e7c9a7;
}

.upload-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 54px;
  height: 54px;
  color: var(--pa-primary);
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 15px;
}

.upload-badge--ready {
  color: var(--pa-teal);
  background: #f0fdfa;
  border-color: #99f6e4;
}

.upload-badge .el-icon {
  font-size: 25px;
}

.upload-title {
  max-width: 100%;
  margin: 16px 0 6px;
  overflow: hidden;
  color: var(--pa-ink);
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.015em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-desc {
  margin: 0;
  color: var(--pa-muted);
  font-size: 13px;
  line-height: 1.6;
}

.upload-note {
  margin-top: 12px;
  color: #98a2b3;
  font-size: 10px;
  letter-spacing: 0.03em;
}

.upload-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 4px 2px;
}

.upload-chain {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--pa-muted);
  font-size: 10px;
  font-weight: 600;
}

.upload-chain i {
  color: #c9b99f;
  font-family: var(--pa-mono);
  font-style: normal;
}

.btn-icon {
  margin-left: 5px;
}

.upload-aside {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.aside-card {
  padding: 20px;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: var(--pa-radius);
  box-shadow: var(--pa-shadow);
}

.aside-card h3 {
  margin: 8px 0 13px;
  color: var(--pa-ink);
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.aside-list {
  padding: 0;
  margin: 0;
  list-style: none;
}

.aside-list li {
  position: relative;
  padding: 8px 0 8px 15px;
  color: var(--pa-text-soft);
  font-size: 12px;
  border-top: 1px solid var(--pa-line);
}

.aside-list li::before {
  position: absolute;
  top: 14px;
  left: 0;
  width: 5px;
  height: 5px;
  content: "";
  background: var(--pa-amber);
  border-radius: 50%;
}

.aside-card--dark {
  display: flex;
  align-items: flex-start;
  gap: 15px;
  color: #f8fafc;
  background: #0b1220;
  border-color: #273449;
}

.aside-number {
  color: #fbbf24;
  font-size: 28px;
  font-weight: 700;
  line-height: 1;
}

.aside-card--dark b {
  display: block;
  margin: 4px 0 5px;
  font-size: 13px;
}

.aside-card--dark small {
  display: block;
  color: #98a2b3;
  font-size: 10px;
  line-height: 1.65;
}

.history-card {
  margin-top: 18px;
}

.score-cell {
  color: var(--pa-primary-strong);
  font-size: 13px;
  font-weight: 700;
}

@media (max-width: 980px) {
  .upload-layout {
    grid-template-columns: 1fr;
  }

  .upload-aside {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
}

@media (max-width: 680px) {
  .upload-card :deep(.el-card__body) {
    padding: 12px;
  }

  .upload-zone {
    min-height: 240px;
    padding: 26px 16px;
  }

  .upload-actions {
    align-items: stretch;
    flex-direction: column;
  }

  .upload-actions .el-button {
    width: 100%;
  }

  .upload-chain {
    justify-content: center;
    order: 2;
  }

  .upload-aside {
    grid-template-columns: 1fr;
  }
}
</style>
