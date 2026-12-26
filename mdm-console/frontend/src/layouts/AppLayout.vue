<script setup lang="ts">
/**
 * 后台骨架：左侧分组菜单（由 router/menus.ts 配置驱动，见 012 spec AC-01~AC-03）+ 顶栏。
 * 密码修改已迁至「个人中心 / 账号安全」页，顶栏下拉仅做跳转。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { computed } from "vue"
import { useRoute, useRouter } from "vue-router"

import { MENU_GROUPS, type MenuGroup } from "@/router/menus"
import { useAuthStore } from "@/stores/auth"

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

/** 按权限过滤子项并隐藏无任何可见子项的一级分组（AC-02） */
const visibleGroups = computed<MenuGroup[]>(() =>
  MENU_GROUPS.map((group) => ({
    ...group,
    children: group.children.filter((item) => !item.permission || auth.hasPerm(item.permission)),
  })).filter((group) => group.children.length > 0),
)

/** 当前路由所属分组 */
const activeGroupTitle = computed(
  () =>
    visibleGroups.value.find((group) => group.children.some((item) => item.path === route.path))
      ?.title ?? "",
)

/** Element Plus 仅在初始化时读取 default-openeds，故用 activeGroupTitle 作为 key 触发重新展开（AC-03） */
const defaultOpeneds = computed(() => (activeGroupTitle.value ? [activeGroupTitle.value] : []))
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
    void router.push("/profile/security")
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
      <el-menu
        :key="activeGroupTitle"
        :default-active="activeMenu"
        :default-openeds="defaultOpeneds"
        router
        class="layout__menu"
        background-color="#1f2d3d"
        text-color="#c0c4cc"
        active-text-color="#ffffff"
      >
        <el-sub-menu v-for="group in visibleGroups" :key="group.title" :index="group.title">
          <template #title>{{ group.title }}</template>
          <el-menu-item v-for="item in group.children" :key="item.path" :index="item.path">
            {{ item.title }}
          </el-menu-item>
        </el-sub-menu>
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
