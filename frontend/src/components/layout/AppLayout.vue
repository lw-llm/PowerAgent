<template>
  <el-container class="app-layout">
    <el-aside width="252px" class="sidebar-aside" :class="{ 'is-open': sidebarOpen }">
      <Sidebar @navigate="closeSidebar" />
    </el-aside>

    <button
      v-if="sidebarOpen"
      class="sidebar-scrim"
      type="button"
      aria-label="关闭导航"
      @click="closeSidebar"
    />

    <el-container class="content-shell" direction="vertical">
      <el-header class="app-header">
        <div class="header-inner" :class="{ 'header-inner--wide': headerWide }">
          <div class="header-left">
            <button
              class="menu-toggle"
              type="button"
              aria-label="打开导航"
              @click="sidebarOpen = !sidebarOpen"
            >
              <span class="menu-bars" aria-hidden="true">
                <i /><i /><i />
              </span>
            </button>
            <div class="header-context">
              <div class="header-eyebrow">POWERAGENT / WORKSPACE</div>
              <div class="header-title">{{ pageTitle }}</div>
            </div>
          </div>

          <div class="header-right">
            <span class="header-meta">
              <span class="pa-status-dot" />
              4 Agents · HITL 签审
            </span>
            <span class="header-divider" />
            <el-dropdown @command="handleCommand">
              <button class="user-chip" type="button">
                <span class="user-avatar">{{ userInitial }}</span>
                <span class="user-meta">
                  <b>{{ displayName }}</b>
                  <small>{{ roleLabel }}</small>
                </span>
                <el-icon class="user-caret"><ArrowDown /></el-icon>
              </button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="logout">退出登录</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>
      </el-header>

      <!-- 路由懒加载进度条：点击菜单项后立即可见，消除"没反应"假象 -->
      <div class="nav-progress-bar" :class="{ active: navigating }" />

      <el-main class="app-main">
        <!-- keep-alive 仅保留 QAChatView 状态，导航离开时冻结而非销毁，
             保证会话列表和消息记录在切换 Agent 后完整保留。
             routerViewKey 变化（错误恢复）时会销毁缓存，这是可接受的折中。 -->
        <router-view v-slot="{ Component }" :key="routerViewKey">
          <keep-alive :include="['QAChatView']">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup lang="ts">
import { computed, onErrorCaptured, ref, watch } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import Sidebar from './Sidebar.vue'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const sidebarOpen = ref(false)

const pageTitle = computed(() => (route.meta.title as string | undefined) ?? '工作台')
const headerWide = computed(() => route.meta.wide === true)
const displayName = computed(() => auth.user?.username ?? '当前用户')
const userInitial = computed(() => (displayName.value.trim().slice(0, 1) || 'P').toUpperCase())
const roleLabel = computed(() => {
  const role = auth.user?.role
  if (role === 'reviewer') return '校审人'
  if (role === 'admin') return '管理员'
  return '设计人员'
})

watch(
  () => route.fullPath,
  () => {
    sidebarOpen.value = false
  },
)

function closeSidebar() {
  sidebarOpen.value = false
}

// 路由切换期间（含懒加载 JS chunk 下载）显示顶部进度条
const navigating = ref(false)
router.beforeEach(() => {
  navigating.value = true
})
router.afterEach(() => {
  navigating.value = false
})

// 错误边界：捕获 RouterView 及所有子组件的渲染崩溃。
// 当 RouterView 的 componentUpdateFn 因 DOM 状态异常（el = null）抛出时，
// 通过更换 key 强制 RouterView 重新挂载，使其渲染当前正确路由，避免页面永久卡死。
const routerViewKey = ref(0)
let lastRecoveryAt = 0
onErrorCaptured((_err, _instance, _info) => {
  const now = Date.now()
  // 500ms 冷却，防止同一错误循环触发
  if (now - lastRecoveryAt > 500) {
    lastRecoveryAt = now
    routerViewKey.value++
  }
  return false // 阻止错误继续向上冒泡
})

function handleCommand(cmd: string) {
  if (cmd === 'logout') {
    auth.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
.app-layout {
  min-height: 100vh;
  background: transparent;
}

.sidebar-aside {
  width: 252px;
  flex-shrink: 0;
  overflow: hidden;
  background: #0b1220;
}

.content-shell {
  min-width: 0;
}

.app-header {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  height: 76px;
  padding: 0 32px;
  background: rgba(244, 240, 231, 0.86);
  border-bottom: 1px solid rgba(227, 218, 201, 0.86);
  backdrop-filter: blur(16px);
}

.header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  max-width: 1180px;
  height: 100%;
  margin: 0 auto;
}

.header-inner--wide {
  max-width: 1320px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.menu-toggle {
  display: none;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  color: var(--pa-ink);
  cursor: pointer;
  background: rgba(255, 253, 248, 0.72);
  border: 1px solid var(--pa-line);
  border-radius: 10px;
}

.menu-toggle:hover {
  border-color: var(--pa-line-strong);
}

.menu-bars {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 15px;
}

.menu-bars i {
  display: block;
  width: 100%;
  height: 1.5px;
  background: var(--pa-ink);
  border-radius: 2px;
}

.header-context {
  min-width: 0;
}

.header-eyebrow {
  margin-bottom: 2px;
  color: var(--pa-muted);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.17em;
  line-height: 1.3;
}

.header-title {
  overflow: hidden;
  color: var(--pa-ink);
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.015em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 18px;
}

.header-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: #667085;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.header-divider {
  width: 1px;
  height: 26px;
  background: var(--pa-line);
}

.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  padding: 5px 8px 5px 5px;
  font: inherit;
  color: var(--pa-text);
  cursor: pointer;
  appearance: none;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 999px;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.user-chip:hover {
  background: rgba(255, 253, 248, 0.7);
  border-color: var(--pa-line);
}

.user-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: #fffdf8;
  font-size: 13px;
  font-weight: 750;
  background: linear-gradient(145deg, #344054, #101828);
  border: 1px solid #475467;
  border-radius: 50%;
}

.user-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 1px;
  line-height: 1.25;
}

.user-meta b {
  max-width: 110px;
  overflow: hidden;
  color: var(--pa-ink);
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-meta small {
  color: var(--pa-muted);
  font-size: 10px;
}

.user-caret {
  color: var(--pa-muted);
  font-size: 12px;
}

.app-main {
  padding: 28px 32px 36px;
  overflow-y: auto;
  background: transparent;
}

.sidebar-scrim {
  position: fixed;
  inset: 0;
  z-index: 70;
  padding: 0;
  cursor: pointer;
  background: rgba(16, 24, 40, 0.48);
  border: 0;
  backdrop-filter: blur(3px);
}

@media (min-width: 981px) {
  .sidebar-scrim {
    display: none;
  }
}

@media (max-width: 980px) {
  .sidebar-aside {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 80;
    box-shadow: 24px 0 70px -30px rgba(0, 0, 0, 0.65);
    transform: translateX(-100%);
    transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1);
  }

  .sidebar-aside.is-open {
    transform: translateX(0);
  }

  .menu-toggle {
    display: inline-flex;
  }

  .app-header {
    height: 68px;
    padding: 0 16px;
  }

  .header-meta,
  .header-divider {
    display: none;
  }

  .app-main {
    padding: 20px 16px 28px;
  }
}

@media (max-width: 560px) {
  .user-meta {
    display: none;
  }

  .header-right {
    gap: 4px;
  }
}
</style>
