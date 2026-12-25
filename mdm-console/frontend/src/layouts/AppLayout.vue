<script setup lang="ts">
/**
 * 后台骨架：左侧菜单（按权限渲染，见 AC-60/AC-63）+ 顶栏（用户名/角色/改密/退出）。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { computed, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import ChangePasswordDialog from "@/components/ChangePasswordDialog.vue"
import { useAuthStore } from "@/stores/auth"

const PERM_ADMINS = "GET /api/admins"
const PERM_ROLES = "GET /api/roles"

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const passwordDialogVisible = ref(false)

const canViewAdmins = computed(() => auth.hasPerm(PERM_ADMINS))
const canViewRoles = computed(() => auth.hasPerm(PERM_ROLES))
const activeMenu = computed(() => route.path)
const pageTitle = computed(() => route.meta.title ?? "")
const displayName = computed(() => auth.user?.displayName || auth.user?.username || "—")
const roleName = computed(() => auth.user?.role.name ?? "—")

async function handleLogout(): Promise<void> {
  try {
    await ElMessageBox.confirm("退出后需要重新登录并验证动态验证码，确认退出？", "退出登录", {
      type: "warning",
      confirmButtonText: "退出登录",
      cancelButtonText: "取消",
    })
  } catch {
    return
  }
  auth.logout()
  ElMessage.success("已退出登录")
  await router.replace("/login")
}

function handleCommand(command: unknown): void {
  const action = String(command)
  if (action === "password") {
    passwordDialogVisible.value = true
    return
  }
  if (action === "logout") {
    void handleLogout()
  }
}
</script>

<template>
  <el-container class="layout">
    <el-aside width="208px" class="layout__aside">
      <div class="layout__brand">MDM 管理控制台</div>
      <el-menu :default-active="activeMenu" router class="layout__menu" background-color="#1f2d3d" text-color="#c0c4cc" active-text-color="#ffffff">
        <el-menu-item index="/overview">总览</el-menu-item>
        <el-menu-item v-if="canViewAdmins" index="/admins">账号管理</el-menu-item>
        <el-menu-item v-if="canViewRoles" index="/roles">角色管理</el-menu-item>
      </el-menu>
    </el-aside>

    <el-container class="layout__body">
      <el-header class="layout__header">
        <div class="layout__title">{{ pageTitle }}</div>
        <div class="layout__actions">
          <span class="layout__user">{{ displayName }}</span>
          <el-tag v-if="auth.isAdmin" size="small" type="danger" effect="plain">管理员</el-tag>
          <el-tag size="small" effect="plain">{{ roleName }}</el-tag>
          <el-dropdown trigger="click" @command="handleCommand">
            <span class="layout__trigger">账户设置</span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="layout__main">
        <router-view />
      </el-main>
    </el-container>

    <ChangePasswordDialog v-model="passwordDialogVisible" />
  </el-container>
</template>

<style scoped>
.layout {
  height: 100%;
}

.layout__aside {
  background-color: #1f2d3d;
  display: flex;
  flex-direction: column;
}

.layout__brand {
  height: 60px;
  line-height: 60px;
  padding: 0 16px;
  color: #ffffff;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.5px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.layout__menu {
  border-right: none;
  flex: 1;
}

.layout__body {
  height: 100%;
  min-width: 0;
}

.layout__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-light);
  height: 60px;
}

.layout__title {
  font-size: 16px;
  font-weight: 600;
}

.layout__actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.layout__user {
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.layout__trigger {
  font-size: 13px;
  color: var(--el-color-primary);
  cursor: pointer;
  outline: none;
}

.layout__main {
  background-color: var(--el-bg-color-page);
  padding: 16px;
  overflow: auto;
}
</style>
