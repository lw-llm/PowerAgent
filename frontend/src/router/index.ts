import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/components/layout/AppLayout.vue'),
      meta: { requiresAuth: true },
      children: [
        {
          path: '',
          redirect: '/dashboard',
        },
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '工作台', wide: true },
        },
        // AI 助手（统一入口）
        {
          path: 'chat',
          name: 'chat',
          component: () => import('@/views/UnifiedChatView.vue'),
          meta: { title: 'AI 助手', wide: true },
        },
        // QA 问答
        {
          path: 'qa',
          name: 'qa',
          component: () => import('@/views/qa/QAChatView.vue'),
          meta: { title: '规范智能问答', wide: true },
        },
        // 计算书校验
        {
          path: 'calc',
          name: 'calc',
          component: () => import('@/views/calc/CalcSubmitView.vue'),
          meta: { title: '计算书校验' },
        },
        {
          path: 'calc/:submissionId',
          name: 'calc-result',
          component: () => import('@/views/calc/CalcResultView.vue'),
          meta: { title: '计算书校验结果' },
        },
        // 设计文件校审
        {
          path: 'review',
          name: 'review',
          component: () => import('@/views/review/DesignUploadView.vue'),
          meta: { title: '设计文件校审' },
        },
        {
          path: 'review/:reviewId',
          name: 'review-report',
          component: () => import('@/views/review/DesignReportView.vue'),
          meta: { title: '设计文件校审报告' },
        },
        // 技术答辩陪练
        {
          path: 'defense',
          name: 'defense',
          component: () => import('@/views/defense/DefenseSetupView.vue'),
          meta: { title: '技术答辩陪练' },
        },
        {
          path: 'defense/:sessionId',
          name: 'defense-chat',
          component: () => import('@/views/defense/DefenseChatView.vue'),
          meta: { title: '技术答辩进行中' },
        },
        // 校审端（需要校审人/管理员角色）
        {
          path: 'reviewer/calc-review',
          name: 'reviewer-calc-review',
          component: () => import('@/views/reviewer/CalcReviewView.vue'),
          meta: { requiresReviewer: true, title: '计算书签审核查' },
        },
        {
          path: 'reviewer/knowledge-pending',
          name: 'reviewer-knowledge-pending',
          component: () => import('@/views/reviewer/KnowledgePendingView.vue'),
          meta: { requiresReviewer: true, title: '规范条目待补充' },
        },
        {
          path: 'reviewer/design-review',
          name: 'reviewer-design-review',
          component: () => import('@/views/reviewer/DesignReviewView.vue'),
          meta: { requiresReviewer: true, title: '设计文件复核' },
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/dashboard',
    },
  ],
})

router.beforeEach((to, _from, next) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    if (auth.isLoggedIn && to.name === 'login') return next('/dashboard')
    return next()
  }

  if (!auth.isLoggedIn) return next('/login')

  if (to.meta.requiresReviewer && !auth.isReviewer) return next('/dashboard')

  next()
})

export default router
