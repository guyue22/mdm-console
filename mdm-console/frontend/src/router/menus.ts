/**
 * 左侧一级分组与二级页面配置（见 012 spec AC-01~AC-03）。
 * AppLayout 只消费本配置，不硬编码菜单项；后续新模块按分组追加 children 或新增 group。
 * icon 为语义化图标名（对齐 Element Plus 图标命名），本轮不引入图标依赖，仅作配置元信息。
 */
export interface MenuItem {
  /** 与 router 注册路径一致 */
  path: string
  title: string
  /** 有值时以 auth.hasPerm 判定可见性；无值表示登录即可见 */
  permission?: string
  icon?: string
}

export interface MenuGroup {
  title: string
  icon?: string
  children: MenuItem[]
}

export const MENU_GROUPS: MenuGroup[] = [
  {
    title: "工作台",
    icon: "DataBoard",
    children: [{ path: "/overview", title: "总览", icon: "House" }],
  },
  {
    title: "设备管理",
    icon: "Monitor",
    children: [
      { path: "/devices", title: "设备列表", permission: "GET /api/devices", icon: "Cellphone" },
      {
        path: "/device-groups",
        title: "分组管理",
        permission: "GET /api/device-groups",
        icon: "FolderOpened",
      },
      {
        path: "/enrollment-tokens",
        title: "注册令牌",
        permission: "GET /api/enrollment-tokens",
        icon: "Ticket",
      },
    ],
  },
  {
    title: "策略管理",
    icon: "Document",
    children: [
      {
        path: "/policies",
        title: "策略列表",
        permission: "GET /api/policies",
        icon: "Tickets",
      },
      {
        path: "/policy-conflicts",
        title: "冲突检测",
        permission: "GET /api/policy-conflicts",
        icon: "Warning",
      },
    ],
  },
  {
    title: "系统管理",
    icon: "Setting",
    children: [
      {
        path: "/system/admins",
        title: "账号管理",
        permission: "GET /api/admins",
        icon: "User",
      },
      {
        path: "/system/roles",
        title: "角色管理",
        permission: "GET /api/roles",
        icon: "Lock",
      },
    ],
  },
  {
    title: "个人中心",
    icon: "UserFilled",
    children: [{ path: "/profile/security", title: "账号安全", icon: "Key" }],
  },
]
