<template>
  <div class="dashboard pa-page pa-page--wide">
    <header class="dashboard-head pa-fade-up">
      <div>
        <div class="pa-eyebrow">WORKSPACE / DESIGN REVIEW</div>
        <h1 class="pa-title">今天，从哪份文件开始？</h1>
        <p class="pa-subtitle">
          欢迎回来，{{ displayName }}。把设计文件交给 Agent 做第一轮预审，再由校审人签审发布。
        </p>
      </div>
      <div class="head-badges">
        <span class="pa-pill"><span class="pa-status-dot" />4 Agents Ready</span>
        <span class="pa-pill">HITL 签审开启</span>
      </div>
    </header>

    <div class="dashboard-grid pa-fade-up">
      <section class="assistant-hero pa-dark-panel">
        <div class="assistant-hero__top">
          <span class="hero-kicker">UNIFIED ENTRY / 01</span>
          <span class="hero-icon">
            <el-icon><MagicStick /></el-icon>
          </span>
        </div>

        <h2>不想找菜单？<br /><em>直接把需求告诉 AI 助手。</em></h2>
        <p>自动识别意图，路由到规范问答、计算书校验、设计校审或答辩陪练。</p>

        <button class="hero-cta" type="button" @click="router.push('/chat')">
          <span>进入 AI 助手</span>
          <span class="hero-cta__arrow">→</span>
        </button>

        <div class="hero-deco" aria-hidden="true">
          <span v-for="n in 6" :key="n" class="hero-deco__line" :style="{ '--i': n }" />
        </div>
      </section>

      <section class="pipeline-panel pa-panel">
        <div class="panel-head">
          <div>
            <div class="pa-eyebrow">PIPELINE / 02</div>
            <h2 class="pa-h2">一条校审链，从文件到发布</h2>
          </div>
          <span class="panel-mark pa-mono">PA</span>
        </div>

        <div class="metric-grid">
          <div class="metric">
            <span class="metric__num pa-mono">04</span>
            <span class="metric__label">专业 Agent</span>
          </div>
          <div class="metric">
            <span class="metric__num pa-mono">06</span>
            <span class="metric__label">校审维度</span>
          </div>
          <div class="metric">
            <span class="metric__num pa-mono">03</span>
            <span class="metric__label">计算题型</span>
          </div>
          <div class="metric">
            <span class="metric__num pa-mono">01</span>
            <span class="metric__label">人工签审链</span>
          </div>
        </div>

        <div class="pipeline-list">
          <div v-for="(step, i) in pipeline" :key="step.title" class="pipeline-row">
            <span class="pipeline-row__idx pa-mono">0{{ i + 1 }}</span>
            <span class="pipeline-row__dot" />
            <div class="pipeline-row__body">
              <b>{{ step.title }}</b>
              <small>{{ step.desc }}</small>
            </div>
            <span class="pipeline-row__tag">{{ step.tag }}</span>
          </div>
        </div>
      </section>
    </div>

    <div class="pa-section-head">
      <div>
        <div class="pa-eyebrow">AGENTS / 03</div>
        <h2 class="pa-h2">四个专业入口</h2>
      </div>
      <span class="pa-section-note">从最顺手的一条开始</span>
    </div>

    <div class="agent-grid">
      <article
        v-for="(card, index) in featureCards"
        :key="card.route"
        class="agent-card"
        role="button"
        tabindex="0"
        @click="router.push(card.route)"
        @keydown.enter="router.push(card.route)"
      >
        <div class="agent-card__top">
          <span class="agent-card__index pa-mono">0{{ index + 1 }}</span>
          <span class="agent-card__icon">
            <el-icon><component :is="card.icon" /></el-icon>
          </span>
        </div>
        <div class="agent-card__body">
          <span class="agent-card__tag">{{ card.tag }}</span>
          <h3>{{ card.title }}</h3>
          <p>{{ card.desc }}</p>
        </div>
        <div class="agent-card__foot">
          <span>{{ card.action }}</span>
          <span class="agent-card__arrow">→</span>
        </div>
      </article>
    </div>

    <section class="hitl-panel pa-panel">
      <div class="hitl-copy">
        <div class="pa-eyebrow">HITL / 04</div>
        <h2 class="pa-h2">AI 不替人签字</h2>
        <p>
          AI 只做预审和定位，校审人确认后才发布最终结论。问题清单保留维度、定位与修改建议，
          签审记录可追溯。
        </p>
      </div>
      <div class="hitl-steps">
        <div class="hitl-step">
          <span class="pa-mono">01</span>
          <b>AI 预审</b>
          <small>六维评分 + 问题清单</small>
        </div>
        <div class="hitl-arrow">→</div>
        <div class="hitl-step">
          <span class="pa-mono">02</span>
          <b>人工签审</b>
          <small>改分 / 批注 / 确认</small>
        </div>
        <div class="hitl-arrow">→</div>
        <div class="hitl-step">
          <span class="pa-mono">03</span>
          <b>发布归档</b>
          <small>终评 + 可追溯报告</small>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  ChatDotRound,
  Document,
  MagicStick,
  Microphone,
  Postcard,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()
const displayName = computed(() => auth.user?.username ?? '设计师')

const pipeline = [
  { title: '上传设计文件', desc: 'PDF / DOCX，单文件不超过 20MB', tag: 'INPUT' },
  { title: '六维 AI 预审', desc: '规范、自洽、设备、图文、可施工、完整性', tag: 'REVIEW' },
  { title: '校审人签审', desc: '逐维改分、批注，确认后发布', tag: 'HITL' },
  { title: '发布归档', desc: '生成可追溯的终评报告', tag: 'PUBLISH' },
]

const featureCards = [
  {
    icon: ChatDotRound,
    tag: 'QA AGENT',
    title: '规范智能问答',
    desc: '规范条文与设计手册问答，混合检索 + 精排，回答标注条文与版本。',
    action: '开始问答',
    route: '/qa',
  },
  {
    icon: Document,
    tag: 'CALC AGENT',
    title: '计算书校验',
    desc: '参数、过程、公式分题型预校验，校审人签审后发布。',
    action: '提交计算书',
    route: '/calc',
  },
  {
    icon: Postcard,
    tag: 'REVIEW AGENT',
    title: '设计文件校审',
    desc: '六维度校审评分，逐条给出定位、规范依据与修改建议。',
    action: '上传设计文件',
    route: '/review',
  },
  {
    icon: Microphone,
    tag: 'DEFENSE AGENT',
    title: '技术答辩陪练',
    desc: '技术基础 + 方案深挖双线追问，输出五维度答辩报告。',
    action: '开始答辩',
    route: '/defense',
  },
]
</script>

<style scoped>
.dashboard-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 26px;
}

.head-badges {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
}

.dashboard-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(420px, 0.88fr);
  gap: 18px;
}

.assistant-hero {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 330px;
  padding: 26px 28px 28px;
}

.assistant-hero__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.hero-kicker {
  color: #d97706;
  font-family: var(--pa-mono);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.hero-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  color: #fbbf24;
  background: rgba(245, 158, 11, 0.1);
  border: 1px solid rgba(245, 158, 11, 0.18);
  border-radius: 10px;
}

.hero-icon .el-icon {
  font-size: 18px;
}

.assistant-hero h2 {
  max-width: 490px;
  margin: 30px 0 12px;
  color: #f8fafc;
  font-size: clamp(25px, 2.6vw, 36px);
  font-weight: 800;
  letter-spacing: -0.04em;
  line-height: 1.22;
}

.assistant-hero h2 em {
  color: #fbbf24;
  font-style: normal;
}

.assistant-hero p {
  max-width: 460px;
  margin: 0;
  color: #98a2b3;
  font-size: 13px;
  line-height: 1.8;
}

.hero-cta {
  display: inline-flex;
  align-items: center;
  gap: 20px;
  align-self: flex-start;
  margin-top: auto;
  padding: 11px 15px;
  color: #111827;
  font-size: 12px;
  font-weight: 750;
  cursor: pointer;
  background: #fbbf24;
  border: 1px solid #fcd34d;
  border-radius: 10px;
  box-shadow: 0 12px 28px -16px rgba(245, 158, 11, 0.8);
  transition: background-color 0.16s ease, transform 0.16s ease;
}

.hero-cta:hover {
  background: #fcd34d;
  transform: translateY(-1px);
}

.hero-cta__arrow {
  font-family: var(--pa-mono);
  font-size: 15px;
}

.hero-deco {
  position: absolute;
  right: 22px;
  bottom: 24px;
  width: 190px;
  height: 130px;
  pointer-events: none;
  opacity: 0.65;
}

.hero-deco__line {
  position: absolute;
  right: calc(var(--i) * 12px);
  bottom: calc(var(--i) * 12px);
  width: calc(36px + var(--i) * 22px);
  height: calc(36px + var(--i) * 22px);
  border-top: 1px solid rgba(245, 158, 11, 0.22);
  border-right: 1px solid rgba(245, 158, 11, 0.16);
  border-radius: 0 8px 0 0;
}

.pipeline-panel {
  padding: 24px 24px 18px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
}

.panel-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  color: var(--pa-primary);
  font-size: 11px;
  font-weight: 700;
  background: var(--pa-amber-soft);
  border: 1px solid #fde68a;
  border-radius: 10px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1px;
  margin: 22px 0 20px;
  overflow: hidden;
  background: var(--pa-line);
  border: 1px solid var(--pa-line);
  border-radius: 12px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 13px 12px;
  background: #fbf7ee;
}

.metric__num {
  color: var(--pa-ink);
  font-size: 25px;
  font-weight: 700;
  line-height: 1;
}

.metric__label {
  color: var(--pa-muted);
  font-size: 10px;
  font-weight: 600;
}

.pipeline-list {
  display: flex;
  flex-direction: column;
}

.pipeline-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 43px;
  border-top: 1px solid var(--pa-line);
}

.pipeline-row__idx {
  width: 20px;
  color: #98a2b3;
  font-size: 9px;
}

.pipeline-row__dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  background: var(--pa-amber);
  border-radius: 50%;
  box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.12);
}

.pipeline-row__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 1px;
}

.pipeline-row__body b {
  color: var(--pa-text);
  font-size: 12px;
  font-weight: 650;
}

.pipeline-row__body small {
  overflow: hidden;
  color: var(--pa-muted);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pipeline-row__tag {
  color: #98a2b3;
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.agent-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.agent-card {
  display: flex;
  flex-direction: column;
  min-height: 238px;
  padding: 17px 18px 16px;
  text-align: left;
  cursor: pointer;
  background: var(--pa-card);
  border: 1px solid var(--pa-line);
  border-radius: var(--pa-radius);
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.03);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.agent-card:hover {
  border-color: #dbc7a9;
  box-shadow: var(--pa-shadow-lift);
  transform: translateY(-3px);
}

.agent-card:focus-visible {
  outline: 2px solid var(--pa-amber);
  outline-offset: 2px;
}

.agent-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.agent-card__index {
  color: #b6aa94;
  font-size: 10px;
  font-weight: 700;
}

.agent-card__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  color: var(--pa-primary);
  background: #fdf3e3;
  border: 1px solid #f4dfc6;
  border-radius: 10px;
}

.agent-card__icon .el-icon {
  font-size: 17px;
}

.agent-card__body {
  flex: 1;
  margin-top: 20px;
}

.agent-card__tag {
  color: var(--pa-primary);
  font-size: 8px;
  font-weight: 800;
  letter-spacing: 0.12em;
}

.agent-card h3 {
  margin: 6px 0 8px;
  color: var(--pa-ink);
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.agent-card p {
  margin: 0;
  color: var(--pa-muted);
  font-size: 12px;
  line-height: 1.7;
}

.agent-card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 18px;
  padding-top: 12px;
  color: var(--pa-primary-strong);
  font-size: 11px;
  font-weight: 700;
  border-top: 1px solid var(--pa-line);
}

.agent-card__arrow {
  font-family: var(--pa-mono);
  font-size: 15px;
  transition: transform 0.18s ease;
}

.agent-card:hover .agent-card__arrow {
  transform: translateX(3px);
}

.hitl-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 36px;
  margin-top: 22px;
  padding: 24px 26px;
}

.hitl-copy {
  max-width: 500px;
}

.hitl-copy p {
  margin: 9px 0 0;
  color: var(--pa-muted);
  font-size: 12px;
  line-height: 1.75;
}

.hitl-steps {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.hitl-step {
  display: flex;
  flex-direction: column;
  min-width: 98px;
  gap: 3px;
  padding: 11px 13px;
  background: #fbf7ee;
  border: 1px solid var(--pa-line);
  border-radius: 11px;
}

.hitl-step span {
  color: var(--pa-primary);
  font-size: 9px;
}

.hitl-step b {
  color: var(--pa-text);
  font-size: 11px;
  font-weight: 700;
}

.hitl-step small {
  color: var(--pa-muted);
  font-size: 9px;
}

.hitl-arrow {
  color: #c9b99f;
  font-family: var(--pa-mono);
  font-size: 13px;
}

@media (max-width: 1180px) {
  .dashboard-grid {
    grid-template-columns: 1fr;
  }

  .assistant-hero {
    min-height: 300px;
  }

  .agent-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .dashboard-head {
    align-items: flex-start;
    flex-direction: column;
    gap: 12px;
  }

  .head-badges {
    flex-wrap: wrap;
  }

  .assistant-hero {
    min-height: 320px;
    padding: 21px 20px;
  }

  .hero-deco {
    right: -18px;
    bottom: 10px;
    opacity: 0.45;
  }

  .pipeline-panel {
    padding: 20px 18px 14px;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .agent-grid {
    grid-template-columns: 1fr;
  }

  .agent-card {
    min-height: 200px;
  }

  .hitl-panel {
    align-items: flex-start;
    flex-direction: column;
    gap: 18px;
    padding: 20px 18px;
  }

  .hitl-steps {
    width: 100%;
    align-items: stretch;
  }

  .hitl-step {
    flex: 1;
    min-width: 0;
    padding: 9px 10px;
  }

  .hitl-arrow {
    align-self: center;
  }
}
</style>
