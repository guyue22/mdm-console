/**
 * 路由表 + 全局守卫（见 001 spec §9.2、012 spec AC-04/AC-05、002 spec AC-43/AC-44、004 spec AC-46、dev standards §4.4）。
 * 仅注册新路径；/admins、/roles 不再注册，由 catch-all 重定向至 / → /overview。
 * 守卫顺序：未登录 → /login?redirect=；有 token 未加载 user → fetchMe()；已登录访问 /login → /；meta.permission 不满足 → 提示并回 /overview。
 */
import { ElMessage } from "element-plus"
import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router"

import AppLayout from "@/layouts/AppLayout.vue"
import { useAuthStore } from "@/stores/auth"

declare module "vue-router" {
  interface RouteMeta {
    /** 无需登录即可访问（登录页） */
    public?: boolean
    /** 访问该路由所需的接口权限键（形如 "GET /api/admins"） */
    permission?: string
    title?: string
  }
}

const LOGIN_PATH = "/login"
const HOME_PATH = "/overview"

const routes: RouteRecordRaw[] = [
  {
    path: LOGIN_PATH,
    name: "login",
    component: () => import("@/modules/auth/views/LoginView.vue"),
    meta: { public: true, title: "登录" },
  },
  {
    path: "/",
    component: AppLayout,
    children: [
      { path: "", name: "root", redirect: HOME_PATH },
      {
        path: "overview",
        name: "overview",
        component: () => import("@/modules/overview/views/OverviewView.vue"),
        meta: { title: "总览" },
      },
      {
        path: "devices",
        name: "devices",
        component: () => import("@/modules/device/views/DevicesView.vue"),
        meta: { title: "设备列表", permission: "GET /api/devices" },
      },
      {
        path: "device-groups",
        name: "device-groups",
        component: () => import("@/modules/device/views/DeviceGroupsView.vue"),
        meta: { title: "分组管理", permission: "GET /api/device-groups" },
      },
      {
        path: "enrollment-tokens",
        name: "enrollment-tokens",
        component: () => import("@/modules/device/views/EnrollmentTokensView.vue"),
        meta: { title: "注册令牌", permission: "GET /api/enrollment-tokens" },
      },
      {
        path: "policies",
        name: "policies",
        component: () => import("@/modules/policy/views/PoliciesView.vue"),
        meta: { title: "策略列表", permission: "GET /api/policies" },
      },
      {
        path: "policy-conflicts",
        name: "policy-conflicts",
        component: () => import("@/modules/policy/views/PolicyConflictsView.vue"),
        meta: { title: "冲突检测", permission: "GET /api/policy-conflicts" },
      },
      {
        path: "system/admins",
        name: "admins",
        component: () => import("@/modules/system/views/AdminsView.vue"),
        meta: { title: "账号管理", permission: "GET /api/admins" },
      },
      {
        path: "system/roles",
        name: "roles",
        component: () => import("@/modules/system/views/RolesView.vue"),
        meta: { title: "角色管理", permission: "GET /api/roles" },
      },
      {
        path: "profile/security",
        name: "profile-security",
        component: () => import("@/modules/profile/views/ProfileSecurityView.vue"),
        meta: { title: "账号安全" },
      },
    ],
  },
  {
    path: "/:pathMatch(.*)*",
    name: "not-found",
    redirect: "/",
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  const isPublic = to.meta.public === true

  if (!auth.token) {
    if (isPublic) {
      return true
    }
    return { path: LOGIN_PATH, query: { redirect: to.fullPath } }
  }

  // 有 token 但还没加载用户信息：先拉一次（失败视为登录态失效）
  if (!auth.loaded) {
    try {
      await auth.fetchMe()
    } catch {
      auth.logout()
      if (isPublic) {
        return true
      }
      return { path: LOGIN_PATH, query: { redirect: to.fullPath } }
    }
  }

  if (to.path === LOGIN_PATH) {
    return { path: "/" }
  }

  const required = to.meta.permission
  if (required && !auth.hasPerm(required)) {
    ElMessage.warning("无权限")
    return { path: HOME_PATH }
  }

  return true
})

export default router
