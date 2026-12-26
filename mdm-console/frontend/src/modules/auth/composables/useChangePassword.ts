/**
 * 修改密码提交逻辑（见 001 spec §9.4 / AC-19、012 spec AC-06）。
 * 供 ChangePasswordDialog.vue 与 ProfileSecurityView.vue 共用，避免两份独立实现分叉。
 * 两个信封各自独立 nonce，统一走 shared/crypto.ts 的 encryptCredential + withCredentialRetry；
 * 密码仅存于表单本地 reactive，提交后（成功或失败）立即清空。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { reactive, ref } from "vue"
import { useRouter } from "vue-router"

import { changePassword } from "@/modules/auth/api"
import { toErrorMessage } from "@/shared/http"
import { encryptCredential, withCredentialRetry } from "@/shared/crypto"
import { validatePasswordRule, type ValidatorCallback } from "@/shared/validators"
import { useAuthStore } from "@/stores/auth"

export function useChangePassword() {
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

  /** 校验 → 双信封加密提交 → 成功后清登录态并跳登录页；返回是否成功 */
  async function submit(): Promise<boolean> {
    if (!formRef.value || submitting.value) {
      return false
    }
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) {
      return false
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
      auth.logout()
      await router.replace("/login")
      return true
    } catch (error) {
      ElMessage.error(toErrorMessage(error))
      return false
    } finally {
      clearPasswords()
      submitting.value = false
    }
  }

  return { formRef, form, rules, submitting, clearPasswords, resetForm, submit }
}
