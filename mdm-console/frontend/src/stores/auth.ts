/**
 * 认证状态（Pinia setup 风格）。只放 token / user / permissions 三类状态。
 * 见 dev standards §4.4：token 持久化到 localStorage；其它任何凭证（mfaToken、密码、密文）都不落 storage。
 */
import { defineStore } from "pinia"
import { computed, ref } from "vue"

import { getMe, login as loginApi, verifyMfa as verifyMfaApi } from "@/modules/auth/api"
import { TOKEN_STORAGE_KEY } from "@/shared/http"
import type { LoginResponse, MeResponse, MfaVerifyResponse, UserInfo } from "@/shared/types"

export const useAuthStore = defineStore("auth", () => {
  const token = ref<string | null>(localStorage.getItem(TOKEN_STORAGE_KEY))
  const user = ref<UserInfo | null>(null)
  const permissions = ref<string[]>([])
  /** user/permissions 是否已从后端拉取（路由守卫据此决定是否 fetchMe） */
  const loaded = ref(false)

  const isAuthenticated = computed(() => token.value !== null)
  const isAdmin = computed(() => user.value?.role.isAdmin === true)
  const roleName = computed(() => user.value?.role.name ?? "")

  /** 权限判定：内置管理员角色放行一切，否则要求权限键在集合内（见 AC-60/AC-63） */
  function hasPerm(key: string): boolean {
    if (user.value?.role.isAdmin) {
      return true
    }
    return permissions.value.includes(key)
  }

  function setToken(next: string): void {
    token.value = next
    localStorage.setItem(TOKEN_STORAGE_KEY, next)
  }

  /** 第一步：密文凭证登录。返回 step 等，mfaToken 由调用页面持有，不写入 store/storage */
  function login(username: string, credential: string): Promise<LoginResponse> {
    return loginApi({ username, credential })
  }

  /** 第二步：校验 TOTP；成功后保存 access token 并拉取当前用户 */
  async function verifyMfa(mfaToken: string, code: string): Promise<MfaVerifyResponse> {
    const response = await verifyMfaApi({ mfaToken, code })
    setToken(response.accessToken)
    await fetchMe()
    return response
  }

  /** 重新拉取 /auth/me（权限可能已被管理员调整，每次启动都重新拉） */
  async function fetchMe(): Promise<MeResponse> {
    const me = await getMe()
    user.value = me.user
    permissions.value = Array.isArray(me.permissions) ? me.permissions : []
    loaded.value = true
    return me
  }

  function logout(): void {
    token.value = null
    user.value = null
    permissions.value = []
    loaded.value = false
    localStorage.removeItem(TOKEN_STORAGE_KEY)
  }

  return {
    token,
    user,
    permissions,
    loaded,
    isAuthenticated,
    isAdmin,
    roleName,
    hasPerm,
    setToken,
    login,
    verifyMfa,
    fetchMe,
    logout,
  }
})
