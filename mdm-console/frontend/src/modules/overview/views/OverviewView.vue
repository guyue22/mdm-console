<script setup lang="ts">
/**
 * 总览页（见 001 spec §9.2、AC-61）：欢迎语、当前账号与角色、可访问接口数量、后续模块占位。
 */
import { computed } from "vue"

import { useAuthStore } from "@/stores/auth"
import { formatDateTime } from "@/shared/format"

const auth = useAuthStore()

const displayName = computed(() => auth.user?.displayName || auth.user?.username || "—")
const username = computed(() => auth.user?.username ?? "—")
const roleName = computed(() => auth.user?.role.name ?? "—")
const permissionCount = computed(() => auth.permissions.length)
const lastLoginAt = computed(() => formatDateTime(auth.user?.lastLoginAt ?? null))
const totpStatus = computed(() => (auth.user?.totpBound ? "已绑定" : "未绑定"))
</script>

<template>
  <div class="page overview">
    <el-card shadow="never" class="overview__welcome">
      <h2 class="overview__title">你好，{{ displayName }}</h2>
      <p class="overview__desc">
        欢迎使用 MDM 管理控制台。当前登录账号 <strong>{{ username }}</strong>，所属角色
        <strong>{{ roleName }}</strong>
        <el-tag v-if="auth.isAdmin" size="small" type="danger" effect="plain">管理员</el-tag>
        ，可访问接口权限 <strong>{{ permissionCount }}</strong> 项。
      </p>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <span class="overview__card-title">当前账号</span>
      </template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="显示名">{{ displayName }}</el-descriptions-item>
        <el-descriptions-item label="用户名">{{ username }}</el-descriptions-item>
        <el-descriptions-item label="角色">
          {{ roleName }}
          <el-tag v-if="auth.user?.role.isDefault" size="small" effect="plain">默认角色</el-tag>
          <el-tag v-if="auth.isAdmin" size="small" type="danger" effect="plain">管理员</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="可访问接口权限">{{ permissionCount }} 项</el-descriptions-item>
        <el-descriptions-item label="动态验证码（TOTP）">{{ totpStatus }}</el-descriptions-item>
        <el-descriptions-item label="上次登录">{{ lastLoginAt }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <span class="overview__card-title">后续模块</span>
      </template>
      <el-empty
        description="设备注册与分组、策略下发、补丁合规、审计日志等模块开发中，当前仅开放认证与角色权限管理。"
      />
    </el-card>
  </div>
</template>

<style scoped>
.overview__welcome {
  border-left: 3px solid var(--el-color-primary);
}

.overview__title {
  margin: 0 0 8px;
  font-size: 18px;
  font-weight: 600;
}

.overview__desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
}

.overview__card-title {
  font-size: 15px;
  font-weight: 600;
}
</style>
