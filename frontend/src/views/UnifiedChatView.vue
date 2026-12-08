<template>
  <div class="chat-page pa-page pa-page--wide">
    <div class="chat-panel">
      <!-- 顶部说明 -->
      <div class="chat-topbar">
        <div class="chat-title">
          <span class="chat-title__mark">
            <el-icon><MagicStick /></el-icon>
          </span>
          <div>
            <b>AI 助手</b>
            <small>统一入口 · 自动路由到专业 Agent</small>
          </div>
        </div>
        <span class="chat-topbar__meta">INTENT ROUTER</span>
      </div>

      <!-- 消息区 -->
      <div class="chat-messages" ref="messagesEl">
        <div v-if="messages.length === 0 && !isStreaming" class="empty-state">
          <BrandMark :size="48" />
          <div class="pa-eyebrow">ONE PROMPT, RIGHT AGENT</div>
          <h2>把需求说出来，<br />剩下的交给路由。</h2>
          <p>描述你要查规范、校计算书、审设计文件或练答辩，AI 会自动判断并转给合适的 Agent。</p>
          <div class="example-queries">
            <button
              v-for="q in exampleQueries"
              :key="q"
              class="example-query"
              type="button"
              @click="sendExample(q)"
            >
              <span>{{ q }}</span>
              <span class="example-arrow">→</span>
            </button>
          </div>
        </div>

        <template v-for="(msg, i) in messages" :key="i">
          <!-- 路由决策卡片（仅 assistant 消息有） -->
          <RoutingDecisionCard
            v-if="msg.routingDecision"
            :agent-type="msg.routingDecision.agent_type"
            :agent-display="msg.routingDecision.agent_display"
            :confidence="msg.routingDecision.confidence"
            :reason="msg.routingDecision.reason"
            :execution-mode="msg.routingDecision.execution_mode"
          />

          <!-- 多 Agent 协同管道计划卡片 -->
          <PipelinePlanCard
            v-if="msg.pipelinePlan"
            :title="msg.pipelinePlan.title"
            :intro="msg.pipelinePlan.intro"
            :steps="msg.pipelinePlan.steps"
          />

          <!-- 普通气泡（pipeline_plan 消息无需气泡） -->
          <ChatBubble v-if="!msg.pipelinePlan" :role="msg.role" :sources="msg.sources">
            <!-- 引导消息：带跳转按钮 -->
            <template v-if="msg.guidance">
              <p style="margin: 0 0 10px">{{ msg.guidance.message }}</p>
              <el-button
                v-if="msg.guidance.action_label"
                type="primary"
                size="small"
                @click="router.push(msg.guidance.action_url)"
              >
                {{ msg.guidance.action_label }} →
              </el-button>
            </template>
            <MarkdownRenderer v-else :content="msg.content" />
          </ChatBubble>
        </template>

        <!-- 流式气泡 -->
        <template v-if="isStreaming">
          <RoutingDecisionCard
            v-if="streamingRouting"
            :agent-type="streamingRouting.agent_type"
            :agent-display="streamingRouting.agent_display"
            :confidence="streamingRouting.confidence"
            :reason="streamingRouting.reason"
            :execution-mode="streamingRouting.execution_mode"
          />
          <ChatBubble role="assistant">
            <template v-if="streamingText">
              <MarkdownRenderer :content="streamingText" />
            </template>
            <span v-else-if="progressStage" class="progress-hint">
              <span class="dot" /><span class="dot" /><span class="dot" />
              {{ progressStage }}
            </span>
            <span v-else class="thinking">
              <span class="dot" /><span class="dot" /><span class="dot" />
            </span>
          </ChatBubble>
        </template>
      </div>

      <!-- 输入区 -->
      <div class="chat-input-area">
        <div class="composer">
          <el-input
            ref="inputRef"
            v-model="inputText"
            type="textarea"
            :rows="3"
            placeholder="直接描述你的需求，例如：帮我校审这份 110kV 变电站设计文件…"
            resize="none"
            :disabled="isStreaming"
            @keydown="handleKeydown"
          />
          <div class="input-actions">
            <div class="input-tools">
              <span class="input-hint">Enter 发送 · Shift+Enter 换行</span>
              <el-tag v-if="lastAnswerMode" size="small" :type="answerModeTagType">
                {{ answerModeLabel }}
              </el-tag>
            </div>
            <el-button
              type="primary"
              :loading="isStreaming"
              :disabled="!inputText.trim() || isStreaming"
              @click="sendMessage"
            >
              发送
              <span class="send-arrow">→</span>
            </el-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { MagicStick } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import ChatBubble from '@/components/chat/ChatBubble.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import RoutingDecisionCard from '@/components/chat/RoutingDecisionCard.vue'
import PipelinePlanCard from '@/components/chat/PipelinePlanCard.vue'
import BrandMark from '@/components/layout/BrandMark.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

interface RoutingDecision {
  agent_type: string
  agent_display: string
  confidence: number
  reason: string
  execution_mode: string
}

interface GuidanceInfo {
  message: string
  action_label: string
  action_url: string
}

interface PipelineStep {
  step: number
  agent_type: string
  label: string
  desc: string
  action_label: string
  action_url: string
  tip: string
}

interface PipelinePlan {
  title: string
  intro: string
  steps: PipelineStep[]
}

interface Message {
  role: 'user' | 'assistant'
  content: string
  sources?: string[]
  routingDecision?: RoutingDecision
  guidance?: GuidanceInfo
  pipelinePlan?: PipelinePlan
}

const messages = ref<Message[]>([])
const inputText = ref('')
const messagesEl = ref<HTMLElement>()
// 固定 session：同一用户始终复用同一 thread，避免 MemorySaver 无限累积
const sessionId = ref(`unified_${auth.user?.userId ?? 'guest'}`)

// 统一入口是单会话：本地存一份，刷新/切路由后不白屏；
// 后端 thread 固定，所以即使换设备，多轮上下文也还在检查点里
const storageKey = computed(() => `power-agent-unified-chat-${auth.user?.userId ?? 'guest'}`)

function saveLocal() {
  try {
    localStorage.setItem(storageKey.value, JSON.stringify(messages.value))
  } catch (e) {
    console.warn('[UnifiedChat] 本地缓存失败', e)
  }
}

function restoreLocal() {
  try {
    const raw = localStorage.getItem(storageKey.value)
    if (!raw) return
    const list = JSON.parse(raw) as Message[]
    if (Array.isArray(list)) messages.value = list
  } catch {
    /* 缓存坏了就当没有 */
  }
}

const isStreaming = ref(false)
const streamingText = ref('')
const streamingRouting = ref<RoutingDecision | null>(null)
const progressStage = ref('')
const lastAnswerMode = ref('')
const lastConfidence = ref(0)
const lastSources = ref<string[]>([])

const exampleQueries = [
  'GB 50059 对 35kV 变电站主变容量选择有什么要求？',
  '我想提交计算书校验',
  '帮我校审一份 110kV 变电站电气一次设计文件',
  '我要开始技术答辩陪练',
  '帮我准备设计交付前的资料清单',
]

const answerModeTagType = computed(() => {
  if (lastAnswerMode.value === 'rag') return 'success'
  if (lastAnswerMode.value === 'general') return 'warning'
  return 'info'
})

const answerModeLabel = computed(() => {
  const map: Record<string, string> = {
    rag: `RAG ${lastConfidence.value}%`,
    general: '通用回答',
    llm_direct: 'LLM直答',
  }
  return map[lastAnswerMode.value] ?? lastAnswerMode.value
})

function sendExample(q: string) {
  inputText.value = q
  sendMessage()
}

function handleKeydown(e: KeyboardEvent) {
  if (e.isComposing) return
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    sendMessage()
  }
}

async function sendMessage() {
  const text = inputText.value.trim()
  if (!text || isStreaming.value) return

  inputText.value = ''
  messages.value.push({ role: 'user', content: text })
  saveLocal()
  await scrollToBottom()

  isStreaming.value = true
  streamingText.value = ''
  streamingRouting.value = null
  progressStage.value = ''
  lastAnswerMode.value = ''
  lastSources.value = []

  let pendingRouting: RoutingDecision | null = null
  let pendingGuidance: GuidanceInfo | null = null
  let pendingPipelinePlan: PipelinePlan | null = null

  try {
    const apiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://localhost:8000'
    const resp = await fetch(`${apiBase}/api/v1/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${auth.token}`,
      },
      body: JSON.stringify({
        session_id: sessionId.value,
        message: text,
      }),
    })

    if (resp.status === 401) {
      localStorage.removeItem('power-agent-token')
      localStorage.removeItem('power-agent-user')
      router.push('/login')
      return
    }
    if (!resp.ok || !resp.body) throw new Error(`HTTP ${resp.status}`)

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buf += decoder.decode(value, { stream: true })
      const lines = buf.split('\n')
      buf = lines.pop() ?? ''

      for (const line of lines) {
        if (!line.startsWith('data:')) continue
        const raw = line.slice(5).trim()
        if (!raw) continue

        try {
          const evt = JSON.parse(raw)

          if (evt.type === 'routing_decision') {
            pendingRouting = {
              agent_type:     evt.agent_type,
              agent_display:  evt.agent_display,
              confidence:     evt.confidence,
              reason:         evt.reason,
              execution_mode: evt.execution_mode,
            }
            // 立刻显示路由卡片（流式气泡上方）
            streamingRouting.value = pendingRouting
            await scrollToBottom()

          } else if (evt.type === 'progress') {
            progressStage.value = evt.stage

          } else if (evt.type === 'token') {
            progressStage.value = ''
            streamingText.value += evt.content
            await scrollToBottom()

          } else if (evt.type === 'guidance') {
            pendingGuidance = {
              message:      evt.message,
              action_label: evt.action_label ?? '',
              action_url:   evt.action_url ?? '',
            }

          } else if (evt.type === 'pipeline_plan') {
            pendingPipelinePlan = {
              title: evt.title,
              intro: evt.intro,
              steps: evt.steps ?? [],
            }
            await scrollToBottom()

          } else if (evt.type === 'meta') {
            lastAnswerMode.value = evt.answer_mode ?? ''
            lastConfidence.value = Math.round((evt.confidence ?? 0) * 100)
            lastSources.value    = evt.sources ?? []

          } else if (evt.type === 'error') {
            throw new Error(evt.message ?? 'SSE error')
          }
        } catch {
          // 忽略非 JSON 行
        }
      }
    }

    // 流结束：将流式内容固化为消息
    if (pendingPipelinePlan) {
      messages.value.push({
        role:            'assistant',
        content:         '',
        routingDecision: pendingRouting ?? undefined,
        pipelinePlan:    pendingPipelinePlan,
      })
    } else if (pendingGuidance) {
      messages.value.push({
        role:            'assistant',
        content:         pendingGuidance.message,
        routingDecision: pendingRouting ?? undefined,
        guidance:        pendingGuidance,
      })
    } else if (streamingText.value) {
      messages.value.push({
        role:            'assistant',
        content:         streamingText.value,
        sources:         lastSources.value,
        routingDecision: pendingRouting ?? undefined,
      })
    }
    saveLocal()

  } catch (err) {
    ElMessage.error('请求失败，请重试')
    console.error('[UnifiedChat SSE]', err)
  } finally {
    isStreaming.value = false
    streamingText.value = ''
    streamingRouting.value = null
    progressStage.value = ''
    saveLocal()
    await scrollToBottom()
  }
}

async function scrollToBottom() {
  await nextTick()
  if (messagesEl.value) {
    messagesEl.value.scrollTop = messagesEl.value.scrollHeight
  }
}

onMounted(() => {
  restoreLocal()
  scrollToBottom()
})
</script>

<style scoped>
.chat-page {
  display: flex;
  height: calc(100vh - 142px);
  min-height: 540px;
}

.chat-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: var(--pa-radius);
  box-shadow: var(--pa-shadow);
}

.chat-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 20px;
  border-bottom: 1px solid var(--pa-line);
}

.chat-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.chat-title__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  color: var(--pa-primary-strong);
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 9px;
}

.chat-title__mark .el-icon {
  font-size: 15px;
}

.chat-title b {
  display: block;
  color: var(--pa-ink);
  font-size: 13px;
  font-weight: 750;
}

.chat-title small {
  display: block;
  margin-top: 1px;
  color: var(--pa-muted);
  font-size: 9px;
}

.chat-topbar__meta {
  color: #b6aa94;
  font-family: var(--pa-mono);
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.chat-messages {
  flex: 1;
  padding: 23px 25px;
  overflow-y: auto;
  background:
    radial-gradient(circle at 100% 0%, rgba(245, 158, 11, 0.035), transparent 24%),
    var(--pa-card);
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  max-width: 680px;
  margin: 5vh auto 0;
  text-align: center;
}

.empty-state h2 {
  margin: 12px 0 8px;
  color: var(--pa-ink);
  font-size: 29px;
  font-weight: 800;
  letter-spacing: -0.045em;
  line-height: 1.22;
}

.empty-state p {
  max-width: 500px;
  margin: 0;
  color: var(--pa-muted);
  font-size: 13px;
  line-height: 1.75;
}

.example-queries {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  width: 100%;
  gap: 7px;
  margin-top: 22px;
  text-align: left;
}

.example-query {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 42px;
  padding: 9px 12px;
  color: var(--pa-text-soft);
  font-size: 11px;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
  background: #fbf7ee;
  border: 1px solid var(--pa-line);
  border-radius: 10px;
  transition: color 0.15s ease, background-color 0.15s ease, border-color 0.15s ease;
}

.example-query:hover {
  color: var(--pa-primary-strong);
  background: #fdf3e3;
  border-color: #e7c9a7;
}

.example-query:last-child:nth-child(odd) {
  grid-column: 1 / -1;
}

.example-arrow {
  flex-shrink: 0;
  color: #b6aa94;
  font-family: var(--pa-mono);
  font-size: 13px;
}

.chat-input-area {
  padding: 14px 18px 18px;
  background: #fbf7ee;
  border-top: 1px solid var(--pa-line);
}

.composer {
  padding: 8px 9px 9px;
  background: #fffdf8;
  border: 1px solid var(--pa-line);
  border-radius: 13px;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.composer:focus-within {
  border-color: #d6b58e;
  box-shadow: 0 0 0 3px rgba(180, 83, 9, 0.07);
}

.composer :deep(.el-textarea__inner) {
  padding: 5px 6px;
  background: transparent;
  border: 0;
  box-shadow: none;
}

.composer :deep(.el-textarea__inner:focus) {
  box-shadow: none;
}

.input-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 6px;
}

.input-tools {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.input-hint {
  color: #b6aa94;
  font-size: 9px;
}

.send-arrow {
  margin-left: 5px;
  font-family: var(--pa-mono);
  font-size: 13px;
}

.thinking,
.progress-hint {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 0;
  color: var(--pa-muted);
  font-size: 12px;
}

.dot {
  width: 6px;
  height: 6px;
  background: var(--pa-amber);
  border-radius: 50%;
  animation: bounce 1.2s infinite ease-in-out;
}

.dot:nth-child(2) { animation-delay: 0.2s; }
.dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes bounce {
  0%, 80%, 100% { opacity: 0.35; transform: scale(0.7); }
  40% { opacity: 1; transform: scale(1.1); }
}

@media (max-width: 760px) {
  .chat-page {
    height: auto;
    min-height: 0;
  }

  .chat-panel {
    min-height: 70vh;
  }

  .chat-messages {
    padding: 18px 14px;
  }

  .chat-input-area {
    padding: 11px 12px 13px;
  }

  .input-hint,
  .chat-topbar__meta {
    display: none;
  }

  .empty-state h2 {
    font-size: 24px;
  }

  .example-queries {
    grid-template-columns: 1fr;
  }

  .example-query:last-child:nth-child(odd) {
    grid-column: auto;
  }
}
</style>
