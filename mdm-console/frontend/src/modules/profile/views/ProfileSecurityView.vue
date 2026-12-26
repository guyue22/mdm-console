<script setup lang="ts">
/**
 * 个人中心 / 账号安全页（见 012 spec AC-06）。
 * 展示本人信息 + 修改密码表单；提交逻辑复用 useChangePassword（双信封 + withCredentialRetry）。
 */
import { computed } from "vue"

import { useChangePassword } from "@/modules/auth/composables/useChangePassword"
import { formatDateTime } from "@/shared/format"
import { useAuthStore } from "@/stores/auth"

const auth = useAuthStore()
const { formRef, form, rules, submitting, resetForm, submit } = useChangePassword()

const user = computed(() => auth.user)
const displayName = computed(() => user.value?.displayName || user.value?.username || "—")
const roleName = computed(() => user.value?.role.name ?? "—")
const totpText = computed(() => (user.value?.totpBound ? "已绑定" : "未绑定"))
const lastLogin = computed(() => formatDateTime(user.value?.lastLoginAt))

async function handleSubmit(): Promise<void> {
  await submit()
}
</script>

<template>
  <div class="page">
    <el-card class="page__card" shadow="never">
      <template #header>本人信息</template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="用户名">{{ user?.username ?? "—" }}</el-descriptions-item>
        <el-descriptions-item label="显示名">{{ displayName }}</el-descriptions-item>
        <el-descriptions-item label="角色">{{ roleName }}</el-descriptions-item>
        <el-descriptions-item label="动态验证码">{{ totpText }}</el-descriptions-item>
        <el-descriptions-item label="上次登录">{{ lastLogin }}</el-descriptions-item>
        <el-descriptions-item label="账号 ID">{{ user?.id ?? "—" }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card class="page__card" shadow="never">
      <template #header>修改密码</template>
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="120px"
        class="security-form"
        @submit.prevent
      >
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
        <el-form-item>
          <el-button type="primary" :loading="submitting" @click="handleSubmit">确认修改</el-button>
          <el-button :disabled="submitting" @click="resetForm">重置</el-button>
        </el-form-item>
      </el-form>
      <p class="text-muted">修改成功后当前登录状态会失效，需要使用新密码重新登录。</p>
    </el-card>
  </div>
</template>

<style scoped>
.security-form {
  max-width: 480px;
}
</style>
