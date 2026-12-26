<script setup lang="ts">
/**
 * 登录页（见 001 spec §9.1、AC-55~AC-59）。
 * 步骤 1：用户名 + 密码（密码只存本地 ref，提交前 RSA-OAEP 加密成 credential，提交后立即清空）。
 * 步骤 2：动态验证码；若后端返回 TOTP_SETUP 则展示本地生成的二维码 + 手动密钥。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { toDataURL } from "qrcode"
import { onMounted, reactive, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import { ApiError, UNAUTHORIZED_CODE, toErrorMessage } from "@/shared/http"
import { useAuthStore } from "@/stores/auth"
import type { LoginStep } from "@/shared/types"
import { encryptCredential, withCredentialRetry } from "@/shared/crypto"

type Phase = "CREDENTIAL" | "MFA"

const DEFAULT_LANDING = "/overview"
const MFA_CODE_PATTERN = /^\d{6}$/
const QR_SIZE = 200

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const step = ref<Phase>("CREDENTIAL")
const mfaMode = ref<LoginStep>("TOTP_REQUIRED")
const mfaToken = ref("")
const qrDataUrl = ref("")
const manualSecret = ref("")
const expiresInSeconds = ref(0)
const submitting = ref(false)

const credentialFormRef = ref<FormInstance>()
const mfaFormRef = ref<FormInstance>()

const credentialForm = reactive({
  username: "",
  password: "",
})

const mfaForm = reactive({
  code: "",
})

const credentialRules: FormRules = {
  username: [{ required: true, message: "请输入用户名", trigger: "blur" }],
  password: [{ required: true, message: "请输入密码", trigger: "blur" }],
}

const mfaRules: FormRules = {
  code: [
    { required: true, message: "请输入动态验证码", trigger: "blur" },
    { pattern: MFA_CODE_PATTERN, message: "动态验证码为 6 位数字", trigger: "blur" },
  ],
}

const expiresInMinutes = ref(0)

function resolveRedirect(): string {
  const redirect = route.query.redirect
  if (
    typeof redirect === "string" &&
    redirect.startsWith("/") &&
    !redirect.startsWith("//") &&
    !redirect.startsWith("/login")
  ) {
    return redirect
  }
  return DEFAULT_LANDING
}

async function prepareQrCode(otpauthUri: string): Promise<void> {
  qrDataUrl.value = ""
  if (!otpauthUri) {
    return
  }
  try {
    qrDataUrl.value = await toDataURL(otpauthUri, { width: QR_SIZE, margin: 1 })
  } catch {
    qrDataUrl.value = ""
    ElMessage.warning("二维码生成失败，请使用下方手动密钥完成绑定")
  }
}

function resetMfaState(): void {
  mfaToken.value = ""
  qrDataUrl.value = ""
  manualSecret.value = ""
  expiresInSeconds.value = 0
  expiresInMinutes.value = 0
  mfaForm.code = ""
  mfaMode.value = "TOTP_REQUIRED"
}

function backToCredential(): void {
  step.value = "CREDENTIAL"
  resetMfaState()
  mfaFormRef.value?.clearValidate()
}

async function submitCredential(): Promise<void> {
  if (!credentialFormRef.value || submitting.value) {
    return
  }
  const valid = await credentialFormRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  submitting.value = true
  const username = credentialForm.username.trim()
  try {
    // 密码只在本地 ref 中；1007 时 withCredentialRetry 会重取公钥并重新加密重试一次
    const response = await withCredentialRetry(async () => {
      const credential = await encryptCredential("LOGIN", credentialForm.password)
      return auth.login(username, credential)
    })
    credentialForm.password = ""
    mfaToken.value = response.mfaToken
    mfaMode.value = response.step
    expiresInSeconds.value = response.expiresIn
    expiresInMinutes.value = Math.max(1, Math.round(response.expiresIn / 60))
    if (response.step === "TOTP_SETUP") {
      manualSecret.value = response.secret ?? ""
      await prepareQrCode(response.otpauthUri ?? "")
    } else {
      manualSecret.value = ""
      qrDataUrl.value = ""
    }
    mfaForm.code = ""
    step.value = "MFA"
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    // 无论成功失败都立即清空密码 ref，不留驻内存
    credentialForm.password = ""
    submitting.value = false
  }
}

async function submitMfa(): Promise<void> {
  if (!mfaFormRef.value || submitting.value) {
    return
  }
  const valid = await mfaFormRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  submitting.value = true
  try {
    await auth.verifyMfa(mfaToken.value, mfaForm.code.trim())
    ElMessage.success("登录成功")
    const target = resolveRedirect()
    resetMfaState()
    credentialForm.username = ""
    step.value = "CREDENTIAL"
    await router.replace(target)
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
    // mfaToken 已失效（过期 / 一次性已用 / 校验失败 5 次作废）→ 回到步骤 1 重新登录
    if (error instanceof ApiError && error.code === UNAUTHORIZED_CODE) {
      backToCredential()
    }
  } finally {
    mfaForm.code = ""
    submitting.value = false
  }
}

async function copySecret(): Promise<void> {
  if (!manualSecret.value) {
    return
  }
  try {
    await navigator.clipboard.writeText(manualSecret.value)
    ElMessage.success("密钥已复制")
  } catch {
    ElMessage.warning("当前浏览器不允许读取剪贴板，请手动选择密钥后复制")
  }
}

onMounted(() => {
  if (auth.token) {
    void router.replace(resolveRedirect())
  }
})
</script>

<template>
  <div class="login">
    <div class="login__card">
      <h1 class="login__title">MDM 管理控制台</h1>
      <p class="login__subtitle">Android 设备管理平台 · 管理后台</p>

      <!-- 步骤 1：用户名 + 密码 -->
      <el-form
        v-if="step === 'CREDENTIAL'"
        ref="credentialFormRef"
        :model="credentialForm"
        :rules="credentialRules"
        label-position="top"
        size="large"
        @submit.prevent
      >
        <el-form-item label="用户名" prop="username">
          <el-input
            v-model="credentialForm.username"
            placeholder="请输入用户名"
            autocomplete="username"
            clearable
          />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="credentialForm.password"
            type="password"
            show-password
            placeholder="请输入密码"
            autocomplete="current-password"
            @keyup.enter="submitCredential"
          />
        </el-form-item>
        <el-button
          class="login__submit"
          type="primary"
          size="large"
          :loading="submitting"
          @click="submitCredential"
        >
          登录
        </el-button>
      </el-form>

      <!-- 步骤 2：动态验证码 -->
      <div v-else class="login__mfa">
        <template v-if="mfaMode === 'TOTP_SETUP'">
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="首次登录需绑定动态验证码"
            description="使用手机上的身份验证器 App 扫描二维码（或手动输入密钥），再填入 App 上显示的 6 位验证码完成绑定。"
          />
          <div class="login__qr">
            <img
              v-if="qrDataUrl"
              :src="qrDataUrl"
              alt="TOTP 绑定二维码"
              :width="QR_SIZE"
              :height="QR_SIZE"
            />
            <p v-else class="text-muted">二维码不可用，请使用下方手动密钥完成绑定。</p>
          </div>
          <div class="login__secret">
            <span class="login__secret-label">手动密钥</span>
            <code class="login__secret-value">{{ manualSecret || "—" }}</code>
            <el-button size="small" :disabled="!manualSecret" @click="copySecret">复制</el-button>
          </div>
        </template>
        <p v-else class="login__hint">请输入身份验证器 App 中显示的 6 位动态验证码。</p>

        <el-form
          ref="mfaFormRef"
          :model="mfaForm"
          :rules="mfaRules"
          label-position="top"
          size="large"
          @submit.prevent
        >
          <el-form-item label="动态验证码" prop="code">
            <el-input
              v-model="mfaForm.code"
              maxlength="6"
              placeholder="6 位数字验证码"
              inputmode="numeric"
              autocomplete="one-time-code"
              @keyup.enter="submitMfa"
            />
          </el-form-item>
          <el-button
            class="login__submit"
            type="primary"
            size="large"
            :loading="submitting"
            @click="submitMfa"
          >
            验证并登录
          </el-button>
        </el-form>

        <div class="login__mfa-footer">
          <el-button link type="primary" :disabled="submitting" @click="backToCredential">
            返回上一步
          </el-button>
          <span v-if="expiresInMinutes > 0" class="text-muted">
            请在 {{ expiresInMinutes }} 分钟内完成验证
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login {
  min-height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 16px;
  background: linear-gradient(160deg, #1f2d3d 0%, #2f4a63 100%);
}

.login__card {
  width: 100%;
  max-width: 420px;
  background-color: var(--el-bg-color);
  border-radius: 10px;
  padding: 32px 32px 28px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
}

.login__title {
  margin: 0;
  font-size: 22px;
  font-weight: 600;
  text-align: center;
  color: var(--el-text-color-primary);
}

.login__subtitle {
  margin: 6px 0 24px;
  font-size: 13px;
  text-align: center;
  color: var(--el-text-color-secondary);
}

.login__submit {
  width: 100%;
  margin-top: 4px;
}

.login__mfa {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.login__hint {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.login__qr {
  display: flex;
  justify-content: center;
}

.login__qr img {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.login__secret {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  background-color: var(--el-fill-color-light);
  border-radius: 6px;
}

.login__secret-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  flex-shrink: 0;
}

.login__secret-value {
  flex: 1;
  min-width: 0;
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 13px;
  word-break: break-all;
}

.login__mfa-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
</style>
