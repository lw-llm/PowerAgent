<template>
  <div class="sidebar">
    <div class="brand">
      <BrandMark :size="38" />
      <div class="brand-copy">
        <b>PowerAgent</b>
        <span>电力设计校审</span>
      </div>
    </div>

    <div class="nav-scroll">
      <section class="nav-section">
        <div class="nav-label">工作台</div>
        <RouterLink
          to="/dashboard"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/dashboard') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><House /></el-icon></span>
          <span class="nav-text">总览</span>
        </RouterLink>
        <RouterLink
          to="/chat"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/chat') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><MagicStick /></el-icon></span>
          <span class="nav-text">AI 助手</span>
          <span class="nav-badge">统一入口</span>
        </RouterLink>
      </section>

      <section class="nav-section">
        <div class="nav-label">专业 Agent</div>
        <RouterLink
          to="/qa"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/qa') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><ChatDotRound /></el-icon></span>
          <span class="nav-text">规范智能问答</span>
        </RouterLink>
        <RouterLink
          to="/calc"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/calc') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><Document /></el-icon></span>
          <span class="nav-text">计算书校验</span>
        </RouterLink>
        <RouterLink
          to="/review"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/review') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><Postcard /></el-icon></span>
          <span class="nav-text">设计文件校审</span>
        </RouterLink>
        <RouterLink
          to="/defense"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/defense') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><Microphone /></el-icon></span>
          <span class="nav-text">技术答辩陪练</span>
        </RouterLink>
      </section>

      <section v-if="auth.isReviewer" class="nav-section">
        <div class="nav-label">复核台</div>
        <RouterLink
          to="/reviewer/calc-review"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/reviewer/calc-review') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><EditPen /></el-icon></span>
          <span class="nav-text">计算书签审核查</span>
        </RouterLink>
        <RouterLink
          to="/reviewer/design-review"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/reviewer/design-review') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><Tickets /></el-icon></span>
          <span class="nav-text">设计文件复核</span>
        </RouterLink>
        <RouterLink
          to="/reviewer/knowledge-pending"
          class="nav-item"
          :class="{ 'nav-item--active': isActive('/reviewer/knowledge-pending') }"
          @click="$emit('navigate')"
        >
          <span class="nav-icon"><el-icon><Collection /></el-icon></span>
          <span class="nav-text">规范条目待补充</span>
        </RouterLink>
      </section>
    </div>

    <div class="sidebar-foot">
      <div class="agent-status">
        <div class="agent-status__head">
          <span class="agent-status__dot" />
          <b>4 个 Agent 就绪</b>
        </div>
        <span class="agent-status__list">QA · Calc · Review · Defense</span>
      </div>
      <div class="sidebar-meta">
        <span>HITL 签审链路</span>
        <span>v0.1</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRoute } from 'vue-router'
import {
  ChatDotRound,
  Collection,
  Document,
  EditPen,
  House,
  MagicStick,
  Microphone,
  Postcard,
  Tickets,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import BrandMark from './BrandMark.vue'

defineEmits<{ (e: 'navigate'): void }>()

const auth = useAuthStore()
const route = useRoute()

// 仅用于子路由高亮（纯视觉反馈，不参与导航逻辑）
function isActive(prefix: string) {
  return route.path === prefix || route.path.startsWith(prefix + '/')
}
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  color: #e5e7eb;
  background:
    radial-gradient(circle at 15% 0%, rgba(245, 158, 11, 0.12), transparent 24%),
    linear-gradient(rgba(148, 163, 184, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.045) 1px, transparent 1px),
    #0b1220;
  background-size: auto, 32px 32px, 32px 32px, auto;
}

.brand {
  display: flex;
  align-items: center;
  gap: 11px;
  height: 76px;
  padding: 0 20px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}

.brand-copy b {
  color: #f8fafc;
  font-size: 15px;
  font-weight: 750;
  letter-spacing: -0.01em;
  line-height: 1.2;
}

.brand-copy span {
  color: #98a2b3;
  font-size: 10px;
  letter-spacing: 0.08em;
  line-height: 1.3;
}

.nav-scroll {
  flex: 1;
  padding: 18px 12px 10px;
  overflow-y: auto;
}

.nav-scroll::-webkit-scrollbar {
  width: 4px;
}

.nav-scroll::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.12);
  border: 0;
}

.nav-section + .nav-section {
  margin-top: 22px;
}

.nav-label {
  padding: 0 11px 6px;
  color: #667085;
  font-size: 9px;
  font-weight: 750;
  letter-spacing: 0.18em;
  text-transform: uppercase;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 6px 10px;
  color: #aeb7c4;
  font-size: 13px;
  font-weight: 550;
  text-decoration: none;
  border: 1px solid transparent;
  border-radius: 10px;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease;
}

.nav-item + .nav-item {
  margin-top: 3px;
}

.nav-item:hover {
  color: #f8fafc;
  background: rgba(255, 255, 255, 0.05);
  border-color: rgba(255, 255, 255, 0.06);
}

.nav-item--active {
  color: #fef3c7;
  background: linear-gradient(90deg, rgba(245, 158, 11, 0.16), rgba(245, 158, 11, 0.05));
  border-color: rgba(245, 158, 11, 0.16);
}

.nav-item--active::before {
  position: absolute;
  top: 10px;
  bottom: 10px;
  left: -1px;
  width: 3px;
  content: "";
  background: #f59e0b;
  border-radius: 0 999px 999px 0;
}

.nav-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  flex-shrink: 0;
  color: #98a2b3;
  background: rgba(255, 255, 255, 0.045);
  border-radius: 7px;
}

.nav-item--active .nav-icon {
  color: #fbbf24;
  background: rgba(245, 158, 11, 0.12);
}

.nav-icon .el-icon {
  font-size: 14px;
}

.nav-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav-badge {
  padding: 2px 6px;
  color: #d97706;
  font-size: 8px;
  font-weight: 800;
  letter-spacing: 0.05em;
  background: rgba(245, 158, 11, 0.1);
  border: 1px solid rgba(245, 158, 11, 0.14);
  border-radius: 999px;
}

.sidebar-foot {
  padding: 12px 16px 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.agent-status {
  padding: 12px 13px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 12px;
}

.agent-status__head {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #d0d5dd;
  font-size: 11px;
  font-weight: 650;
}

.agent-status__dot {
  width: 6px;
  height: 6px;
  background: #2dd4bf;
  border-radius: 50%;
  box-shadow: 0 0 0 4px rgba(45, 212, 191, 0.1);
}

.agent-status__list {
  display: block;
  margin-top: 5px;
  color: #667085;
  font-size: 9px;
  letter-spacing: 0.03em;
}

.sidebar-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
  padding: 0 2px;
  color: #475467;
  font-size: 9px;
  letter-spacing: 0.03em;
}
</style>
