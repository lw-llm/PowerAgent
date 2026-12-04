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
        },
        // AI 助手（统一入口）
        {
          path: 'chat',
          name: 'chat',
          component: () => import('@/views/UnifiedChatView.vue'),
        },
        // QA 问答
        {
          path: 'qa',
          name: 'qa',
          component: () => import('@/views/qa/QAChatView.vue'),
        },
        // 计算书校验
        {
          path: 'calc',
          name: 'calc',
          component: () => import('@/views/calc/CalcSubmitView.vue'),
        },
        {
          path: 'calc/:submissionId',
          name: 'calc-result',
          component: () => import('@/views/calc/CalcResultView.vue'),
        },
        // 设计文件校审
        {
          path: 'review',
          name: 'review',
          component: () => import('@/views/review/DesignUploadView.vue'),
        },
        {
          path: 'review/:reviewId',
          name: 'review-report',
          component: () => import('@/views/review/DesignReportView.vue'),
        },
        // 技术答辩陪练
        {
          path: 'defense',
          name: 'defense',
          component: () => import('@/views/defense/DefenseSetupView.vue'),
        },
        {
          path: 'defense/:sessionId',
          name: 'defense-chat',
          component: () => import('@/views/defense/DefenseChatView.vue'),
        },
        // 校审端（需要校审人/管理员角色）
        {
          path: 'reviewer/calc-review',
          name: 'reviewer-calc-review',
          component: () => import('@/views/reviewer/CalcReviewView.vue'),
          meta: { requiresReviewer: true },
        },
        {
          path: 'reviewer/knowledge-pending',
          name: 'reviewer-knowledge-pending',
          component: () => import('@/views/reviewer/KnowledgePendingView.vue'),
          meta: { requiresReviewer: true },
        },
        {
          path: 'reviewer/design-review',
          name: 'reviewer-design-review',
          component: () => import('@/views/reviewer/DesignReviewView.vue'),
          meta: { requiresReviewer: true },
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
