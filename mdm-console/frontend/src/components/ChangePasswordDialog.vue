<script setup lang="ts">
/**
 * 修改密码弹窗（见 001 spec §9.4、AC-19）。
 * 两个信封各自独立 nonce，提交后清空密码 ref；成功后清登录态并要求重新登录。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { reactive, ref, watch } from "vue"
import { useRouter } from "vue-router"

import { changePassword } from "@/api/auth"
import { toErrorMessage } from "@/api/http"
import { useAuthStore } from "@/stores/auth"
import { encryptCredential, withCredentialRetry } from "@/utils/crypto"
import { validatePasswordRule, type ValidatorCallback } from "@/utils/validators"

const visible = defineModel<boolean>({ required: true })

const router = useRouter()
const auth = useAuthStore()

const formRef = ref<FormInstance>()
const submitting = ref(false)
const form = reactive({
  currentPassword: "",
  newPassword: "",
  confirmPassword: "",
})

function validateNewDifferentFromCurrent(
  _rule: unknown,
  value: string,
  callback: ValidatorCallback,
): void {
  if (value && value === form.currentPassword) {
    callback(new Error("新密码不能与当前密码相同"))
    return
  }
  callback()
}

function validateNewDifferentFromUsername(
  _rule: unknown,
  value: string,
  callback: ValidatorCallback,
): void {
  const username = auth.user?.username ?? ""
  if (value && username && value.toLowerCase() === username.toLowerCase()) {
    callback(new Error("新密码不得与用户名相同"))
    return
  }
  callback()
}

function validateConfirmMatches(_rule: unknown, value: string, callback: ValidatorCallback): void {
  if (value !== form.newPassword) {
    callback(new Error("两次输入的新密码不一致"))
    return
  }
  callback()
}

const rules: FormRules = {
  currentPassword: [{ required: true, message: "请输入当前密码", trigger: "blur" }],
  newPassword: [
    { required: true, message: "请输入新密码", trigger: "blur" },
    { validator: validatePasswordRule, trigger: "blur" },
    { validator: validateNewDifferentFromCurrent, trigger: "blur" },
    { validator: validateNewDifferentFromUsername, trigger: "blur" },
  ],
  confirmPassword: [
    { required: true, message: "请再次输入新密码", trigger: "blur" },
    { validator: validateConfirmMatches, trigger: "blur" },
  ],
}

function clearPasswords(): void {
  form.currentPassword = ""
  form.newPassword = ""
  form.confirmPassword = ""
}

function resetForm(): void {
  clearPasswords()
  formRef.value?.clearValidate()
}

watch(visible, (next) => {
  if (next) {
    resetForm()
  }
})

function handleClosed(): void {
  resetForm()
}

async function handleSubmit(): Promise<void> {
  if (!formRef.value || submitting.value) {
    return
  }
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  submitting.value = true
  try {
    // 两个信封由 encryptCredential 各自生成 nonce；1007 时整体重试（重新加密，不重放 nonce）
    await withCredentialRetry(async () => {
      const currentPasswordCipher = await encryptCredential("CHANGE_PASSWORD", form.currentPassword)
      const newPasswordCipher = await encryptCredential("CHANGE_PASSWORD", form.newPassword)
      return changePassword({ currentPasswordCipher, newPasswordCipher })
    })
    ElMessage.success("密码修改成功，请重新登录")
    clearPasswords()
    visible.value = false
    auth.logout()
    await router.replace("/login")
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    clearPasswords()
    submitting.value = false
  }
}

function handleCancel(): void {
  visible.value = false
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="修改密码"
    width="480px"
    :close-on-click-modal="false"
    append-to-body
    @closed="handleClosed"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="96px" @submit.prevent>
      <el-form-item label="当前密码" prop="currentPassword">
        <el-input
          v-model="form.currentPassword"
          type="password"
          show-password
          autocomplete="current-password"
          placeholder="请输入当前密码"
        />
      </el-form-item>
      <el-form-item label="新密码" prop="newPassword">
        <el-input
          v-model="form.newPassword"
          type="password"
          show-password
          autocomplete="new-password"
          placeholder="8–64 位，需同时包含字母与数字"
        />
      </el-form-item>
      <el-form-item label="确认新密码" prop="confirmPassword">
        <el-input
          v-model="form.confirmPassword"
          type="password"
          show-password
          autocomplete="new-password"
          placeholder="请再次输入新密码"
        />
      </el-form-item>
    </el-form>
    <p class="text-muted">修改成功后当前登录状态会失效，需要使用新密码重新登录。</p>
    <template #footer>
      <el-button @click="handleCancel">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">确认修改</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.text-muted {
  margin: 0;
}
</style>
