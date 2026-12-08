<template>
  <div class="calc-submit pa-page">
    <PageHeader
      eyebrow="CALC / 01"
      title="把计算书交给 AI 预校验"
      description="按设计输入、计算过程、公式与表格三类题型分流预校验，校审人签审后发布最终结果。"
    >
      <span class="pa-pill">.docx</span>
      <span class="pa-pill">≤ 20MB</span>
    </PageHeader>

    <el-card class="submit-card">
      <template #header>
        <span>提交计算书</span>
      </template>

      <el-form :model="form" label-width="100px">
        <el-form-item label="计算书">
          <div class="book-row">
            <el-select
              v-model="form.bookCode"
              placeholder="请选择要提交的标准计算书"
              style="flex: 1"
              filterable
              :loading="booksLoading"
            >
              <el-option
                v-for="b in books"
                :key="b.book_code"
                :label="`${b.title}（${b.book_code} · ${b.item_count} 条 / ${b.total_score} 分）`"
                :value="b.book_code"
              />
            </el-select>
            <el-button text type="primary" @click="openCreate">＋ 新建</el-button>
          </div>
        </el-form-item>
        <el-form-item label="计算书文件">
          <el-upload
            ref="uploadRef"
            :auto-upload="false"
            :limit="1"
            accept=".docx"
            :on-change="handleFileChange"
            :on-remove="() => (form.file = null)"
          >
            <el-button :icon="Upload">选择文件</el-button>
            <template #tip>
              <div class="upload-tip">仅支持 .docx 格式，最大 20MB</div>
            </template>
          </el-upload>
        </el-form-item>
        <el-form-item>
          <el-button
            type="primary"
            :loading="loading"
            :disabled="!form.bookCode || !form.file"
            @click="handleSubmit"
          >
            提交校验
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 新建标准核查卷：编号随卷创建，不是提交时手填 -->
    <el-dialog v-model="createVisible" title="新建标准核查卷" width="520px">
      <el-form :model="createForm" label-width="96px">
        <el-form-item label="卷编号" required>
          <el-input v-model="createForm.bookCode" placeholder="如 10KV-PD-YC-002" />
        </el-form-item>
        <el-form-item label="卷名称" required>
          <el-input v-model="createForm.title" placeholder="如 10kV 配电室电气一次计算书" />
        </el-form-item>
        <el-form-item label="每条分值">
          <el-input-number v-model="createForm.scorePerItem" :min="1" :max="100" />
          <span class="upload-tip" style="margin-left: 8px">总分 = 条数 × 每条分值</span>
        </el-form-item>
        <el-form-item label="标准计算书" required>
          <el-upload
            ref="createUploadRef"
            :auto-upload="false"
            :limit="1"
            accept=".docx"
            :on-change="handleCreateFile"
            :on-remove="() => (createForm.file = null)"
          >
            <el-button :icon="Upload">选择文件</el-button>
            <template #tip>
              <div class="upload-tip">按章节自动分流：设计输入 / 计算过程 / 公式与表格，章节标题需形如「1 设计输入」</div>
            </template>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="creating"
          :disabled="!canCreate"
          @click="handleCreate"
        >
          创建
        </el-button>
      </template>
    </el-dialog>

    <!-- 历史提交记录 -->
    <el-card style="margin-top: 16px">
      <template #header>
        <span>历史提交</span>
      </template>
      <EmptyState
        v-if="!recentSubmissions.length"
        title="暂无提交记录"
        description="提交第一份计算书后，校验进度与签审状态会显示在这里。"
      />
      <el-table v-else :data="recentSubmissions" size="small">
        <el-table-column prop="calc_title" label="计算书" />
        <el-table-column prop="submitted_at" label="提交时间" width="180" />
        <el-table-column label="状态" width="140">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button
              text
              type="primary"
              size="small"
              @click="router.push(`/calc/${row.submission_id}`)"
            >
              查看结果
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type UploadFile, type UploadInstance } from 'element-plus'
import { Upload } from '@element-plus/icons-vue'
import { calcApi, type CalcBookItem, type MySubmissionItem } from '@/api/calc'
import PageHeader from '@/components/layout/PageHeader.vue'
import EmptyState from '@/components/layout/EmptyState.vue'

const router = useRouter()
const loading = ref(false)
const form = reactive({ bookCode: '', file: null as File | null })
const books = ref<CalcBookItem[]>([])
const booksLoading = ref(false)
const recentSubmissions = ref<MySubmissionItem[]>([])

// 新建卷弹窗
const createVisible = ref(false)
const creating = ref(false)
const createUploadRef = ref<UploadInstance>()
const createForm = reactive({
  bookCode: '',
  title: '',
  scorePerItem: 10,
  file: null as File | null,
})
const canCreate = computed(
  () => !!createForm.bookCode.trim() && !!createForm.title.trim() && !!createForm.file,
)

async function fetchBooks() {
  booksLoading.value = true
  try {
    const { data } = await calcApi.listBooks()
    books.value = data.items
    // 只有一本时直接选中，省一次点击
    if (!form.bookCode && books.value.length === 1) {
      form.bookCode = books.value[0].book_code
    }
  } catch {
    // 忽略，下拉留空
  } finally {
    booksLoading.value = false
  }
}

async function fetchSubmissions() {
  try {
    const { data } = await calcApi.listMySubmissions()
    recentSubmissions.value = data.items
  } catch {
    // 忽略
  }
}

function handleFileChange(file: UploadFile) {
  form.file = file.raw ?? null
}

function openCreate() {
  createForm.bookCode = ''
  createForm.title = ''
  createForm.scorePerItem = 10
  createForm.file = null
  createUploadRef.value?.clearFiles()
  createVisible.value = true
}

function handleCreateFile(file: UploadFile) {
  createForm.file = file.raw ?? null
}

async function handleCreate() {
  if (!canCreate.value || !createForm.file) return
  creating.value = true
  try {
    const { data } = await calcApi.createBook({
      bookCode: createForm.bookCode.trim(),
      title: createForm.title.trim(),
      scorePerItem: createForm.scorePerItem,
      file: createForm.file,
    })
    ElMessage.success(
      `已建卷 ${data.book_code}：${data.item_count} 条 / ${data.total_score} 分`,
    )
    createVisible.value = false
    createUploadRef.value?.clearFiles()
    await fetchBooks()
    form.bookCode = data.book_code
  } catch {
    // 编号重复等错误已由 client 拦截器提示
  } finally {
    creating.value = false
  }
}

function statusType(status: string) {
  if (status === 'published') return 'success'
  if (status === 'pending_review') return 'warning'
  if (status === 'submitted') return 'danger'
  return 'info'
}

function statusLabel(status: string) {
  if (status === 'published') return '已发布'
  if (status === 'pending_review') return '等待校审人确认'
  if (status === 'ai_processing') return 'AI 校验中'
  if (status === 'submitted') return '处理失败，请重新提交'
  return status
}

async function handleSubmit() {
  if (!form.bookCode || !form.file) return
  loading.value = true
  try {
    await calcApi.submit(form.bookCode, form.file)
    ElMessage.success('提交成功，AI 正在校验中...')
    form.bookCode = ''
    form.file = null
    await fetchSubmissions()
  } catch {
    // 错误已由 client 拦截器处理
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  fetchBooks()
  fetchSubmissions()
})
</script>

<style scoped>
.calc-submit {
  max-width: 1180px;
}

.submit-card {
  max-width: 880px;
}

.upload-tip {
  margin-top: 4px;
  color: var(--pa-muted);
  font-size: 10px;
  line-height: 1.55;
}

.book-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
}

.book-row .el-select {
  flex: 1;
}

.submit-card :deep(.el-upload) {
  width: 100%;
}

.submit-card :deep(.el-upload-list) {
  max-width: 520px;
}

@media (max-width: 680px) {
  .book-row {
    align-items: stretch;
    flex-direction: column;
  }

  .book-row .el-button {
    align-self: flex-start;
  }
}
</style>
