<template>
  <div class="qa-page pa-page pa-page--wide">
    <!-- 左侧：会话列表 -->
    <aside class="session-panel">
      <div class="session-header">
        <div>
          <div class="pa-eyebrow">SESSIONS</div>
          <span class="session-title">会话</span>
        </div>
        <el-button class="new-session" text type="primary" :icon="Plus" @click="newSession">
          新建
        </el-button>
      </div>
      <div class="session-list">
        <div
          v-for="s in sessions"
          :key="s.id"
          class="session-item"
          :class="{ active: s.id === currentSessionId }"
          @click="switchSession(s.id)"
        >
          <span class="session-icon"><el-icon><ChatDotRound /></el-icon></span>
          <span class="session-name">{{ s.name }}</span>
          <el-icon class="delete-btn" @click.stop="deleteSession(s.id)"><Close /></el-icon>
        </div>
      </div>
      <div class="session-foot">
        <span class="pa-status-dot" />
        <span>RAG · Web Search</span>
      </div>
    </aside>

    <!-- 右侧：聊天区 -->
    <section class="chat-panel">
      <div class="chat-topbar">
        <div class="chat-title">
          <span class="chat-title__mark pa-mono">QA</span>
          <div>
            <b>规范智能问答</b>
            <small>条文 / 版本 / 来源可追溯</small>
          </div>
        </div>
        <el-tag v-if="lastAnswerMode" size="small" :type="answerModeTagType">
          {{ answerModeLabel }}
        </el-tag>
      </div>

      <div class="chat-messages" ref="messagesEl">
        <div v-if="messages.length === 0 && !isStreaming" class="empty-state">
          <BrandMark :size="48" />
          <div class="pa-eyebrow">ASK THE CODE</div>
          <h2>问规范，也问为什么。</h2>
          <p>从条文原文、参数取值到计算方法，回答会尽量标注版本与来源。</p>
          <div class="quick-questions">
            <button
              v-for="q in quickQuestions"
              :key="q"
              type="button"
              @click="useQuickQuestion(q)"
            >
              <span>{{ q }}</span>
              <span class="quick-arrow">→</span>
            </button>
          </div>
        </div>

        <ChatBubble
          v-for="(msg, i) in messages"
          :key="i"
          :role="msg.role"
          :sources="msg.sources"
        >
          <MarkdownRenderer :content="msg.content" />
        </ChatBubble>

        <!-- 流式气泡：isStreaming 期间始终显示，token 到达前显示进度/跳点动画 -->
        <ChatBubble v-if="isStreaming" role="assistant">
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
      </div>

      <div class="chat-input-area">
        <div class="composer">
          <el-input
            ref="inputRef"
            v-model="inputText"
            type="textarea"
            :rows="3"
            placeholder="输入规范、参数或计算问题…"
            resize="none"
            :disabled="isStreaming"
            @keydown="handleKeydown"
          />
          <div class="input-actions">
            <div class="input-tools">
              <el-tooltip
                :content="webSearchEnabled ? 'Web Search 已开启：低置信度时先搜索互联网再回答' : 'Web Search 已关闭：低置信度时直接由大模型回答'"
                placement="top"
              >
                <el-switch
                  v-model="webSearchEnabled"
                  :disabled="isStreaming"
                  inline-prompt
                  active-text="联网"
                  inactive-text="规范库"
                  size="small"
                />
              </el-tooltip>
              <span class="input-hint">Enter 发送 · Shift+Enter 换行</span>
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
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted } from 'vue'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'
import { useRouter } from 'vue-router'
import { Plus, ChatDotRound, Close } from '@element-plus/icons-vue'
import { v4 as uuidv4 } from 'uuid'
import { ElMessage } from 'element-plus'
import ChatBubble from '@/components/chat/ChatBubble.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import BrandMark from '@/components/layout/BrandMark.vue'
import { useAuthStore } from '@/stores/auth'

interface Message {
  role: 'user' | 'assistant'
  content: string
  sources?: string[]
}

interface Session {
  id: string
  name: string
  messages: Message[]
  loaded?: boolean   // 消息是否已从服务端拉过
}

const router = useRouter()
const auth = useAuthStore()

const sessions = ref<Session[]>([])
const currentSessionId = ref('')
const messages = ref<Message[]>([])
const inputText = ref('')
const messagesEl = ref<HTMLElement>()

// 本地缓存键：刷新/切路由/HMR 后秒回，服务端接口再补全
const STORAGE_KEY = 'power-agent-qa-sessions'
const CURRENT_KEY = 'power-agent-qa-current'

// 流式状态（本地管理，不用 composable，避免 proxy 缓冲问题）
const isStreaming = ref(false)
const streamingText = ref('')
const progressStage = ref('')   // 进度提示文字
const lastAnswerMode = ref('')
const lastConfidence = ref(0)
const lastSources = ref<string[]>([])

// Web Search 开关（会话级，默认开启）
const webSearchEnabled = ref(true)

const quickQuestions = [
  'GB 50059 对 35kV 变电站主变容量选择有什么要求？',
  '220kV 升压站电气一次设计，主要设备怎么选型？',
  '光伏电站无功补偿容量怎么计算？',
]

function useQuickQuestion(q: string) {
  if (isStreaming.value) return
  inputText.value = q
  void sendMessage()
}

// ── 回答模式标签 ──────────────────────────────────────────────
const answerModeTagType = computed(() => {
  switch (lastAnswerMode.value) {
    case 'rag':           return 'success'   // 绿色
    case 'web_augmented': return 'primary'   // 蓝色
    case 'general':       return 'warning'   // 橙色
    default:              return 'info'      // 灰色 (llm_direct)
  }
})

const answerModeLabel = computed(() => {
  switch (lastAnswerMode.value) {
    case 'rag':           return `RAG ${lastConfidence.value}%`
    case 'web_augmented': return 'Web 增强'
    case 'general':       return '通用回答'
    default:              return 'LLM直答'
  }
})

// ── 会话管理 ──────────────────────────────────────────────────

// 本地快照：只存「这不是什么机密」的问答正文，刷新即可秒回
function saveLocal() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(
      sessions.value.map(s => ({ id: s.id, name: s.name, messages: s.messages }))
    ))
    localStorage.setItem(CURRENT_KEY, currentSessionId.value)
  } catch (e) {
    console.warn('[QA] 本地会话缓存失败', e)
  }
}

function restoreLocal(): boolean {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return false
    const list = JSON.parse(raw) as Session[]
    if (!Array.isArray(list) || list.length === 0) return false
    sessions.value = list.map(s => ({ ...s, loaded: (s.messages?.length ?? 0) > 0 }))
    const saved = localStorage.getItem(CURRENT_KEY) ?? ''
    currentSessionId.value = sessions.value.some(s => s.id === saved)
      ? saved
      : sessions.value[0].id
    const cur = sessions.value.find(s => s.id === currentSessionId.value)
    messages.value = cur ? cur.messages : []
    return true
  } catch {
    return false
  }
}

// 服务端会话列表 + 消息才是权威：本地缓存负责「快」，接口负责「全」
async function fetchServerSessions() {
  try {
    const resp = await fetch(`${API_BASE}/api/v1/qa/sessions`, {
      headers: { Authorization: `Bearer ${auth.token}` },
    })
    if (resp.status === 401) {
      localStorage.removeItem('power-agent-token')
      localStorage.removeItem('power-agent-user')
      router.push('/login')
      return
    }
    if (!resp.ok) return
    const data = await resp.json() as {
      items: { session_id: string; title: string; message_count: number }[]
    }
    const known = new Set(sessions.value.map(s => s.id))
    const remote: Session[] = data.items
      .filter(it => !known.has(it.session_id))
      .map(it => ({ id: it.session_id, name: it.title, messages: [], loaded: false }))
    if (remote.length) {
      sessions.value.push(...remote)
      // 服务端按最后一条消息倒序，接在本地会话后面，顺序仍可读
    }
    saveLocal()
  } catch (e) {
    console.warn('[QA] 拉取会话列表失败', e)
  }
}

// 点开会话时才拉消息，避免一次拉全部正文
async function loadSessionMessages(s: Session, force = false) {
  if (s.loaded && !force) return
  try {
    const resp = await fetch(`${API_BASE}/api/v1/qa/sessions/${encodeURIComponent(s.id)}/messages`, {
      headers: { Authorization: `Bearer ${auth.token}` },
    })
    if (!resp.ok) return
    const data = await resp.json() as {
      messages: { role: 'user' | 'assistant'; content: string; sources?: string[] }[]
    }
    const list: Message[] = data.messages.map(m => ({
      role: m.role,
      content: m.content,
      sources: m.sources ?? [],
    }))
    // 用 splice 保持数组引用不变（messages.value 指向它）
    s.messages.splice(0, s.messages.length, ...list)
    s.loaded = true
    if (s.id === currentSessionId.value) await scrollToBottom()
    saveLocal()
  } catch (e) {
    console.warn('[QA] 拉取会话消息失败', e)
  }
}

function newSession() {
  const id = `designer_session_${uuidv4()}`
  const session: Session = { id, name: `会话 ${sessions.value.length + 1}`, messages: [], loaded: true }
  sessions.value.unshift(session)
  switchSession(id)
}

function switchSession(id: string) {
  if (isStreaming.value) return
  currentSessionId.value = id
  const s = sessions.value.find(s => s.id === id)
  // 直接引用 session.messages，后续只需操作 messages.value，不再单独操作 session.messages
  messages.value = s ? s.messages : []
  saveLocal()
  scrollToBottom()
  if (s) void loadSessionMessages(s)
}

function deleteSession(id: string) {
  const idx = sessions.value.findIndex(s => s.id === id)
  if (idx === -1) return
  sessions.value.splice(idx, 1)
  // 服务端也删：消息、摘要、检查点一起清，刷新后才不会又冒出来
  void fetch(`${API_BASE}/api/v1/qa/sessions/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${auth.token}` },
  }).catch(() => { /* 删除失败保留本地删除结果，下次刷新会重新同步 */ })
  if (currentSessionId.value === id) {
    sessions.value.length > 0 ? switchSession(sessions.value[0].id) : newSession()
  }
  saveLocal()
}

// ── 键盘处理：Enter 发送，Shift+Enter 换行 ────────────────────

function handleKeydown(e: KeyboardEvent) {
  // IME 输入法合成期间（isComposing）不触发发送
  if (e.isComposing) return
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    sendMessage()
  }
}

// ── 发送消息（直接用 fetch 读 ReadableStream，绕过 Vite proxy 缓冲）──

async function sendMessage() {
  const text = inputText.value.trim()
  if (!text || isStreaming.value) return

  if (!currentSessionId.value) newSession()

  // 立即清空输入框，防止用户重复触发
  inputText.value = ''

  const session = sessions.value.find(s => s.id === currentSessionId.value)

  // 追加用户消息（messages.value 就是 session.messages 的引用，只 push 一次）
  const userMsg: Message = { role: 'user', content: text }
  messages.value.push(userMsg)
  if (session && session.messages.filter(m => m.role === 'user').length === 1) {
    session.name = text.slice(0, 20) + (text.length > 20 ? '…' : '')
  }
  saveLocal()

  await scrollToBottom()

  // 开始流式请求
  isStreaming.value = true
  streamingText.value = ''
  progressStage.value = ''
  lastAnswerMode.value = ''
  lastSources.value = []

  try {
    // 直接请求后端，不经过 Vite proxy（避免 proxy 缓冲 SSE 帧）
    const resp = await fetch(`${API_BASE}/api/v1/qa/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${auth.token}`,
      },
      body: JSON.stringify({
        session_id:        currentSessionId.value,
        message:           text,
        enable_web_search: webSearchEnabled.value,
      }),
    })

    if (resp.status === 401) {
      localStorage.removeItem('power-agent-token')
      localStorage.removeItem('power-agent-user')
      router.push('/login')
      return
    }
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`)
    }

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
          if (evt.type === 'progress' && evt.stage) {
            progressStage.value = evt.stage
          } else if (evt.type === 'token' && evt.content) {
            progressStage.value = ''   // 第一个 token 到达，清除进度提示
            streamingText.value += evt.content
            await scrollToBottom()
          } else if (evt.type === 'meta') {
            lastAnswerMode.value = evt.answer_mode ?? ''
            lastConfidence.value = Math.round((evt.confidence ?? 0) * 100)
            lastSources.value = evt.sources ?? []
          } else if (evt.type === 'error') {
            throw new Error(evt.message ?? 'SSE error')
          }
        } catch (parseErr) {
          // 忽略非 JSON 行
        }
      }
    }

    // 流结束，把流式内容固化为消息（只 push 一次，session.messages 就是 messages.value）
    if (streamingText.value) {
      const assistantMsg: Message = {
        role: 'assistant',
        content: streamingText.value,
        sources: lastSources.value,
      }
      messages.value.push(assistantMsg)
    }

  } catch (err) {
    ElMessage.error('请求失败，请重试')
    console.error('[QA SSE]', err)
  } finally {
    isStreaming.value = false
    streamingText.value = ''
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

onMounted(async () => {
  // ① 先秒回本地缓存（刷新不白屏）
  const restored = restoreLocal()
  // ② 再拉服务端会话列表（换设备/清缓存后也能看到历史）
  await fetchServerSessions()

  if (sessions.value.length === 0) {
    newSession()
  } else if (!sessions.value.some(s => s.id === currentSessionId.value)) {
    switchSession(sessions.value[0].id)
  } else if (restored) {
    const cur = sessions.value.find(s => s.id === currentSessionId.value)
    // 本地缓存先渲染，再用服务端最新消息覆盖一次（别的设备可能又聊过）
    if (cur) void loadSessionMessages(cur, true)
  }
  await scrollToBottom()
})
</script>

<style scoped>
.qa-page {
  display: flex;
  gap: 16px;
  height: calc(100vh - 142px);
  min-height: 540px;
}

/* ── 左侧会话列表 ── */
.session-panel {
  display: flex;
  flex-direction: column;
  width: 224px;
  flex-shrink: 0;
  overflow: hidden;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: var(--pa-radius);
  box-shadow: var(--pa-shadow);
}

.session-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 15px 15px 13px;
  border-bottom: 1px solid var(--pa-line);
}

.session-title {
  display: block;
  margin-top: 3px;
  color: var(--pa-ink);
  font-size: 16px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.new-session {
  padding: 4px 0;
  font-size: 11px;
}

.session-list {
  flex: 1;
  padding: 10px;
  overflow-y: auto;
}

.session-item {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 39px;
  padding: 7px 9px;
  color: var(--pa-text-soft);
  font-size: 12px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 9px;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.session-item + .session-item {
  margin-top: 2px;
}

.session-item:hover {
  background: #fbf7ee;
}

.session-item.active {
  color: var(--pa-primary-strong);
  background: #fdf3e3;
  border-color: #f0dcc2;
}

.session-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  color: #98a2b3;
  background: #f4eee1;
  border-radius: 6px;
}

.session-item.active .session-icon {
  color: var(--pa-primary);
  background: #fef3c7;
}

.session-icon .el-icon {
  font-size: 12px;
}

.session-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.delete-btn {
  flex-shrink: 0;
  color: #b6aa94;
  opacity: 0;
  transition: opacity 0.15s ease, color 0.15s ease;
}

.session-item:hover .delete-btn {
  opacity: 1;
}

.delete-btn:hover {
  color: var(--pa-danger) !important;
}

.session-foot {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 11px 15px;
  color: #98a2b3;
  font-size: 9px;
  letter-spacing: 0.04em;
  border-top: 1px solid var(--pa-line);
}

/* ── 右侧聊天区 ── */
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
  font-size: 10px;
  font-weight: 700;
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 9px;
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
  max-width: 620px;
  margin: 6vh auto 0;
  text-align: center;
}

.empty-state h2 {
  margin: 12px 0 7px;
  color: var(--pa-ink);
  font-size: 27px;
  font-weight: 800;
  letter-spacing: -0.04em;
}

.empty-state p {
  max-width: 460px;
  margin: 0;
  color: var(--pa-muted);
  font-size: 13px;
  line-height: 1.75;
}

.quick-questions {
  display: flex;
  flex-direction: column;
  width: min(100%, 560px);
  gap: 7px;
  margin-top: 24px;
}

.quick-questions button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  width: 100%;
  padding: 10px 13px;
  color: var(--pa-text-soft);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
  background: #fbf7ee;
  border: 1px solid var(--pa-line);
  border-radius: 10px;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.quick-questions button:hover {
  color: var(--pa-primary-strong);
  background: #fdf3e3;
  border-color: #e7c9a7;
}

.quick-arrow {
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
  gap: 10px;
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

/* ── 思考中跳点动画 ── */
.thinking {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 0;
}

.progress-hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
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

@media (max-width: 860px) {
  .qa-page {
    flex-direction: column;
    height: auto;
    min-height: 0;
  }

  .session-panel {
    width: 100%;
    max-height: 190px;
  }

  .session-list {
    display: flex;
    gap: 6px;
    overflow-x: auto;
    overflow-y: hidden;
  }

  .session-item {
    width: 190px;
    flex-shrink: 0;
  }

  .session-foot {
    display: none;
  }

  .chat-panel {
    min-height: 64vh;
  }
}

@media (max-width: 560px) {
  .chat-messages {
    padding: 18px 14px;
  }

  .chat-input-area {
    padding: 11px 12px 13px;
  }

  .input-hint {
    display: none;
  }

  .empty-state h2 {
    font-size: 23px;
  }

  .quick-questions {
    margin-top: 18px;
  }

  .quick-questions button {
    font-size: 11px;
  }
}
</style>
