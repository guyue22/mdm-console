<script setup lang="ts">
/**
 * 修改密码弹窗（保留复用，见 001 spec §9.4 / AC-19、012 spec AC-06）。
 * 表单与提交逻辑统一由 useChangePassword 提供，与「账号安全」页共享同一实现。
 */
import { watch } from "vue"

import { useChangePassword } from "@/modules/auth/composables/useChangePassword"

const visible = defineModel<boolean>({ required: true })
const { formRef, form, rules, submitting, resetForm, submit } = useChangePassword()

watch(visible, (next) => {
  if (next) {
    resetForm()
  }
})

function handleClosed(): void {
  resetForm()
}

async function handleSubmit(): Promise<void> {
  const ok = await submit()
  if (ok) {
    visible.value = false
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
