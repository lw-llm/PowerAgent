<template>
  <div class="login-page">
    <section class="login-brand">
      <div class="login-brand__inner">
        <div class="login-brand__top">
          <BrandMark :size="42" />
          <div class="login-brand__name">
            <b>PowerAgent</b>
            <span>电力设计智能校审系统</span>
          </div>
        </div>

        <div class="login-brand__body">
          <div class="login-kicker">DESIGN REVIEW, REIMAGINED</div>
          <h1>把校审经验，<br /><em>装进一条工作流。</em></h1>
          <p class="login-lede">
            规范问答、计算书校验、设计文件六维校审、技术答辩陪练，
            四个 Agent 共用一条可签审的交付链路。
          </p>

          <div class="login-capabilities">
            <div class="capability">
              <span class="capability__index">01</span>
              <div>
                <b>规范问答</b>
                <small>条文 · 版本 · 来源</small>
              </div>
            </div>
            <div class="capability">
              <span class="capability__index">02</span>
              <div>
                <b>文件校审</b>
                <small>六维评分 · 问题定位</small>
              </div>
            </div>
            <div class="capability">
              <span class="capability__index">03</span>
              <div>
                <b>计算书校验</b>
                <small>三类题型 · 人工签审</small>
              </div>
            </div>
            <div class="capability">
              <span class="capability__index">04</span>
              <div>
                <b>技术答辩</b>
                <small>双线追问 · 五维报告</small>
              </div>
            </div>
          </div>
        </div>

        <div class="login-brand__foot">
          <span>POWERAGENT / INTERNAL</span>
          <span>v0.1</span>
        </div>
      </div>
    </section>

    <section class="login-form-panel">
      <div class="login-form-wrap">
        <div class="login-form-head">
          <div class="pa-eyebrow">SECURE ACCESS</div>
          <h2>登录工作台</h2>
          <p>使用设计院账号进入校审链路</p>
        </div>

        <el-form
          ref="formRef"
          class="login-form"
          :model="form"
          :rules="rules"
          label-position="top"
          @submit.prevent="handleLogin"
        >
          <el-form-item label="用户名" prop="username">
            <el-input
              v-model="form.username"
              placeholder="请输入用户名"
              size="large"
              :prefix-icon="User"
            />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              type="password"
              placeholder="请输入密码"
              size="large"
              :prefix-icon="Lock"
              show-password
              @keyup.enter="handleLogin"
            />
          </el-form-item>
          <el-button
            class="login-submit"
            type="primary"
            size="large"
            :loading="loading"
            @click="handleLogin"
          >
            进入工作台
            <span class="submit-arrow">→</span>
          </el-button>
        </el-form>

        <div class="login-form-foot">
          <span class="foot-line" />
          <span>内部系统 · 账号由管理员分配</span>
          <span class="foot-line" />
        </div>
      </div>

      <div class="login-copyright">PowerAgent · 电力设计智能校审系统</div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { authApi } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import BrandMark from '@/components/layout/BrandMark.vue'

const router = useRouter()
const auth = useAuthStore()

const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ username: '', password: '' })

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function handleLogin() {
  await formRef.value?.validate()
  loading.value = true
  try {
    const { data } = await authApi.login({
      username: form.username,
      password: form.password,
    })
    auth.login(data.access_token, {
      userId: data.user_id,
      role: data.role as 'designer' | 'reviewer' | 'admin',
      tenantId: '',
      username: form.username,
    })
    router.push('/dashboard')
  } catch {
    ElMessage.error('用户名或密码错误')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(380px, 0.92fr);
  min-height: 100vh;
  background: var(--pa-paper);
}

.login-brand {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  color: #f8fafc;
  background-color: #0b1220;
  background-image:
    radial-gradient(circle at 78% 12%, rgba(245, 158, 11, 0.2), transparent 28%),
    radial-gradient(circle at 12% 88%, rgba(15, 118, 110, 0.15), transparent 30%),
    linear-gradient(rgba(148, 163, 184, 0.075) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.075) 1px, transparent 1px);
  background-size: auto, auto, 34px 34px, 34px 34px;
  border-right: 1px solid #273449;
}

.login-brand::after {
  position: absolute;
  right: -140px;
  bottom: -160px;
  z-index: -1;
  width: 520px;
  height: 520px;
  content: "";
  border: 1px solid rgba(245, 158, 11, 0.12);
  border-radius: 50%;
  box-shadow:
    0 0 0 46px rgba(245, 158, 11, 0.035),
    0 0 0 92px rgba(245, 158, 11, 0.02);
}

.login-brand__inner {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  padding: 42px 52px 30px;
}

.login-brand__top {
  display: flex;
  align-items: center;
  gap: 13px;
}

.login-brand__name {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.login-brand__name b {
  color: #f8fafc;
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.015em;
}

.login-brand__name span {
  color: #98a2b3;
  font-size: 10px;
  letter-spacing: 0.08em;
}

.login-brand__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  max-width: 620px;
  padding: 48px 0;
}

.login-kicker {
  margin-bottom: 18px;
  color: #fbbf24;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.22em;
}

.login-brand h1 {
  margin: 0;
  color: #f8fafc;
  font-size: clamp(38px, 5vw, 64px);
  font-weight: 800;
  letter-spacing: -0.055em;
  line-height: 1.08;
}

.login-brand h1 em {
  color: #fbbf24;
  font-style: normal;
}

.login-lede {
  max-width: 510px;
  margin: 24px 0 0;
  color: #98a2b3;
  font-size: 14px;
  line-height: 1.9;
}

.login-capabilities {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1px;
  max-width: 560px;
  margin-top: 38px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
}

.capability {
  display: flex;
  align-items: flex-start;
  gap: 13px;
  padding: 16px 17px;
  background: rgba(11, 18, 32, 0.86);
}

.capability__index {
  color: #d97706;
  font-family: var(--pa-mono);
  font-size: 11px;
  font-weight: 700;
  line-height: 1.5;
}

.capability b {
  display: block;
  margin-bottom: 3px;
  color: #e5e7eb;
  font-size: 12px;
  font-weight: 650;
}

.capability small {
  color: #667085;
  font-size: 10px;
}

.login-brand__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #475467;
  font-size: 9px;
  letter-spacing: 0.14em;
}

.login-form-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 44px;
  background:
    radial-gradient(circle at 80% 16%, rgba(245, 158, 11, 0.08), transparent 24%),
    var(--pa-paper);
}

.login-form-panel::before {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  content: "";
  background-image:
    linear-gradient(rgba(16, 24, 40, 0.025) 1px, transparent 1px),
    linear-gradient(90deg, rgba(16, 24, 40, 0.025) 1px, transparent 1px);
  background-size: 28px 28px;
  mask-image: linear-gradient(to bottom, transparent, #000 22%, #000 78%, transparent);
}

.login-form-wrap {
  position: relative;
  z-index: 1;
  width: min(100%, 380px);
}

.login-form-head {
  margin-bottom: 28px;
}

.login-form-head h2 {
  margin: 8px 0 7px;
  color: var(--pa-ink);
  font-size: 30px;
  font-weight: 800;
  letter-spacing: -0.035em;
}

.login-form-head p {
  margin: 0;
  color: var(--pa-muted);
  font-size: 13px;
}

.login-form :deep(.el-form-item) {
  margin-bottom: 20px;
}

.login-form :deep(.el-form-item__label) {
  margin-bottom: 6px;
  color: #475467;
  font-size: 12px;
  font-weight: 650;
}

.login-form :deep(.el-input__wrapper) {
  min-height: 46px;
  padding: 0 14px;
}

.login-submit {
  width: 100%;
  height: 46px;
  margin-top: 8px;
  font-size: 14px;
  letter-spacing: 0.02em;
}

.submit-arrow {
  margin-left: 8px;
  font-family: var(--pa-mono);
  font-size: 15px;
}

.login-form-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 26px;
  color: #98a2b3;
  font-size: 9px;
  letter-spacing: 0.05em;
  white-space: nowrap;
}

.foot-line {
  width: 100%;
  height: 1px;
  background: var(--pa-line);
}

.login-copyright {
  position: absolute;
  right: 44px;
  bottom: 24px;
  left: 44px;
  z-index: 1;
  color: #98a2b3;
  font-size: 9px;
  letter-spacing: 0.08em;
  text-align: center;
}

@media (max-width: 960px) {
  .login-page {
    grid-template-columns: 1fr;
  }

  .login-brand__inner {
    min-height: auto;
    padding: 28px 28px 32px;
  }

  .login-brand__body {
    padding: 38px 0 26px;
  }

  .login-brand h1 {
    font-size: clamp(34px, 8vw, 48px);
  }

  .login-lede {
    margin-top: 18px;
    font-size: 13px;
  }

  .login-capabilities {
    margin-top: 26px;
  }

  .login-brand__foot {
    display: none;
  }

  .login-form-panel {
    min-height: auto;
    padding: 36px 28px 64px;
  }

  .login-copyright {
    right: 28px;
    bottom: 22px;
    left: 28px;
  }
}

@media (max-width: 520px) {
  .login-brand__inner {
    padding: 22px 20px 26px;
  }

  .login-brand__body {
    padding: 30px 0 18px;
  }

  .login-brand h1 {
    font-size: 32px;
  }

  .login-capabilities {
    grid-template-columns: 1fr;
  }

  .capability {
    padding: 13px 14px;
  }

  .login-form-panel {
    padding: 28px 20px 58px;
  }

  .login-form-head h2 {
    font-size: 26px;
  }
}
</style>
