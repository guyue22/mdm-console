<script setup lang="ts">
/**
 * 设备列表页（见 002 spec §6.3、AC-21~AC-28、AC-47；003 spec §6.2、AC-36~AC-42）。
 * 分页 / keyword / 分组 / 状态 / 在线状态筛选；表格展示核心字段 + 归属/资产字段 + 状态 + 在线状态/最后心跳；
 * 行操作：编辑归属、模拟心跳（仅 PUT /api/devices 权限可见）、禁用/启用、退役、删除（除启用外均二次确认）。
 * 每 15 秒静默轮询当前查询（保留筛选与页码、不显示 loading 遮罩），组件卸载/KeepAlive 失活时清除定时器。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from "vue"

import DeviceEditDialog from "@/modules/device/components/DeviceEditDialog.vue"
import {
  deleteDevice,
  disableDevice,
  enableDevice,
  listDevices,
  retireDevice,
  simulateHeartbeat,
} from "@/modules/device/api/devices"
import { listDeviceGroups } from "@/modules/device/api/groups"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem, DeviceItem, DeviceStatus } from "@/shared/types"
import { useAuthStore } from "@/stores/auth"

type TagType = "success" | "warning" | "info"
type OnlineFilter = "all" | "online" | "offline"

const STATUS_LABELS: Record<DeviceStatus, string> = {
  ACTIVE: "启用",
  DISABLED: "已禁用",
  RETIRED: "已退役",
}

const STATUS_TAG_TYPES: Record<DeviceStatus, TagType> = {
  ACTIVE: "success",
  DISABLED: "warning",
  RETIRED: "info",
}

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZES = [10, 20, 50, 100]
/** 003 AC-39：设备列表自动刷新间隔（毫秒） */
const DEVICE_REFRESH_INTERVAL_MS = 15_000
/** 003 AC-31/AC-41：模拟心跳复用 PUT /api/devices 权限键 */
const PERM_PUT_DEVICES = "PUT /api/devices"

interface LoadOptions {
  /** 静默刷新：不显示 loading 遮罩、失败不弹提示（轮询与操作成功后刷新用） */
  silent?: boolean
  /** 强制发起：即使有请求在途也发起，由最新请求结果覆盖（用户操作后的刷新不被并发轮询吞掉） */
  force?: boolean
}

const auth = useAuthStore()

const keyword = ref("")
const groupId = ref<number | undefined>(undefined)
const status = ref<DeviceStatus | undefined>(undefined)
const onlineFilter = ref<OnlineFilter>("all")
const page = ref(1)
const size = ref(DEFAULT_PAGE_SIZE)
const total = ref(0)
const loading = ref(false)
const busyId = ref<number | null>(null)
const heartbeatBusyId = ref<number | null>(null)
const rows = ref<DeviceItem[]>([])
const groups = ref<DeviceGroupItem[]>([])
const editVisible = ref(false)
const editingDevice = ref<DeviceItem | null>(null)

const canPutDevice = computed(() => auth.hasPerm(PERM_PUT_DEVICES))

/** 在线状态三态 → 查询参数（全部不传） */
const onlineParam = computed<boolean | undefined>(() => {
  if (onlineFilter.value === "online") {
    return true
  }
  if (onlineFilter.value === "offline") {
    return false
  }
  return undefined
})

/** 在途请求数 + 最新请求序号：防轮询叠发，并保证并发时以最新请求结果为准 */
let pendingLoads = 0
let latestLoadSeq = 0

function asDevice(row: unknown): DeviceItem {
  return row as DeviceItem
}

async function loadDevices(options: LoadOptions = {}): Promise<void> {
  // 轮询（静默且非强制）在已有请求在途时直接跳过，避免叠发
  if (options.silent && !options.force && pendingLoads > 0) {
    return
  }
  const seq = ++latestLoadSeq
  pendingLoads += 1
  if (!options.silent) {
    loading.value = true
  }
  try {
    const result = await listDevices({
      page: page.value,
      size: size.value,
      keyword: keyword.value.trim() || undefined,
      groupId: groupId.value,
      status: status.value,
      online: onlineParam.value,
    })
    if (seq === latestLoadSeq) {
      rows.value = result.items
      total.value = result.total
    }
  } catch (error) {
    // 静默轮询失败不打扰用户、保留当前列表与筛选；过期请求的失败也不再提示
    if (seq === latestLoadSeq && !options.silent) {
      ElMessage.error(toErrorMessage(error))
    }
  } finally {
    pendingLoads -= 1
    if (pendingLoads === 0) {
      loading.value = false
    }
  }
}

async function loadGroups(): Promise<void> {
  try {
    groups.value = await listDeviceGroups()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  }
}

watch([page, size], () => {
  void loadDevices()
})

// ---------- 15 秒静默轮询（AC-39） ----------
let refreshTimer: ReturnType<typeof setInterval> | null = null

function startAutoRefresh(): void {
  if (refreshTimer !== null) {
    return
  }
  refreshTimer = setInterval(() => {
    void loadDevices({ silent: true })
  }, DEVICE_REFRESH_INTERVAL_MS)
}

function stopAutoRefresh(): void {
  if (refreshTimer !== null) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
}

onMounted(() => {
  void Promise.all([loadDevices(), loadGroups()])
  startAutoRefresh()
})

// KeepAlive 场景：失活清除定时器（不再发请求），重新激活后恢复轮询（startAutoRefresh 幂等）
onActivated(() => {
  startAutoRefresh()
})

onDeactivated(() => {
  stopAutoRefresh()
})

onBeforeUnmount(() => {
  stopAutoRefresh()
})

function handleSearch(): void {
  if (page.value === 1) {
    void loadDevices()
    return
  }
  page.value = 1
}

function handleOnlineFilterChange(): void {
  if (page.value === 1) {
    void loadDevices()
    return
  }
  page.value = 1
}

function handleReset(): void {
  keyword.value = ""
  groupId.value = undefined
  status.value = undefined
  onlineFilter.value = "all"
  handleSearch()
}

async function confirmAction(message: string, title: string): Promise<boolean> {
  try {
    await ElMessageBox.confirm(message, title, {
      type: "warning",
      confirmButtonText: "确定",
      cancelButtonText: "取消",
    })
    return true
  } catch {
    return false
  }
}

async function runAction(
  row: DeviceItem,
  action: () => Promise<unknown>,
  successMessage: string,
): Promise<void> {
  busyId.value = row.id
  try {
    await action()
    ElMessage.success(successMessage)
    await loadDevices()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}

function handleEdit(row: DeviceItem): void {
  editingDevice.value = row
  editVisible.value = true
}

/** 003 AC-38：模拟心跳（不弹表单，空 body 提交），成功后静默刷新当前页 */
async function handleSimulateHeartbeat(row: DeviceItem): Promise<void> {
  if (heartbeatBusyId.value !== null) {
    return
  }
  heartbeatBusyId.value = row.id
  try {
    const result = await simulateHeartbeat(row.id)
    ElMessage.success(result.metadataChanged ? "心跳已上报（元数据已更新）" : "心跳已上报")
    await loadDevices({ silent: true, force: true })
  } catch (error) {
    // DISABLED / RETIRED：后端 400/1006 文案由 ElMessage 原样展示，不破坏当前列表
    ElMessage.error(toErrorMessage(error))
  } finally {
    heartbeatBusyId.value = null
  }
}

async function handleDisable(row: DeviceItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认禁用设备「${row.deviceId}」？禁用后该设备的令牌立即失效。`,
      "禁用设备",
    ))
  ) {
    return
  }
  await runAction(row, () => disableDevice(row.id), "设备已禁用")
}

async function handleEnable(row: DeviceItem): Promise<void> {
  await runAction(row, () => enableDevice(row.id), "设备已启用")
}

async function handleRetire(row: DeviceItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认退役设备「${row.deviceId}」？退役后设备令牌立即失效，且不可再启用。`,
      "退役设备",
    ))
  ) {
    return
  }
  await runAction(row, () => retireDevice(row.id), "设备已退役")
}

async function handleDelete(row: DeviceItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认删除设备「${row.deviceId}」？将同时移除全部分组成员关联，且不可恢复。`,
      "删除设备",
    ))
  ) {
    return
  }
  await runAction(row, () => deleteDevice(row.id), "设备已删除")
}
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <el-input
          v-model="keyword"
          placeholder="设备标识 / 序列号 / 品牌 / 型号 / 资产编号"
          clearable
          class="devices__keyword"
          @keyup.enter="handleSearch"
        />
        <el-select
          v-model="groupId"
          clearable
          placeholder="全部分组"
          class="devices__filter"
        >
          <el-option v-for="group in groups" :key="group.id" :label="group.name" :value="group.id" />
        </el-select>
        <el-select
          v-model="status"
          clearable
          placeholder="全部状态"
          class="devices__filter"
        >
          <el-option label="启用" value="ACTIVE" />
          <el-option label="已禁用" value="DISABLED" />
          <el-option label="已退役" value="RETIRED" />
        </el-select>
        <el-select
          v-model="onlineFilter"
          placeholder="全部在线状态"
          class="devices__filter"
          @change="handleOnlineFilterChange"
        >
          <el-option label="全部" value="all" />
          <el-option label="在线" value="online" />
          <el-option label="离线" value="offline" />
        </el-select>
        <el-button type="primary" @click="handleSearch">搜索</el-button>
        <el-button @click="handleReset">重置</el-button>
      </div>
    </div>

    <el-card class="page__card" shadow="never">
      <el-table :data="rows" v-loading="loading" border stripe>
        <el-table-column prop="deviceId" label="设备标识" min-width="180" show-overflow-tooltip />
        <el-table-column label="品牌 / 型号" min-width="160" show-overflow-tooltip>
          <template #default="scope">
            {{ [asDevice(scope.row).brand, asDevice(scope.row).model].filter(Boolean).join(" ") || "—" }}
          </template>
        </el-table-column>
        <el-table-column label="序列号" min-width="140" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).serial || "—" }}</template>
        </el-table-column>
        <el-table-column label="Android / API" width="130">
          <template #default="scope">
            {{ asDevice(scope.row).androidVersion || "—" }}
            <span v-if="asDevice(scope.row).apiLevel"> / {{ asDevice(scope.row).apiLevel }}</span>
          </template>
        </el-table-column>
        <el-table-column label="ROM" min-width="110" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).rom || "—" }}</template>
        </el-table-column>
        <el-table-column label="安全补丁" width="120">
          <template #default="scope">{{ asDevice(scope.row).securityPatchLevel || "—" }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="scope">
            <el-tag
              :type="STATUS_TAG_TYPES[asDevice(scope.row).status]"
              size="small"
            >
              {{ STATUS_LABELS[asDevice(scope.row).status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="在线状态" width="100">
          <template #default="scope">
            <el-tag
              :type="asDevice(scope.row).online === true ? 'success' : 'info'"
              size="small"
            >
              {{ asDevice(scope.row).online === true ? "在线" : "离线" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="归属部门" min-width="120" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).department || "—" }}</template>
        </el-table-column>
        <el-table-column label="责任人" min-width="100" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).owner || "—" }}</template>
        </el-table-column>
        <el-table-column label="位置" min-width="120" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).location || "—" }}</template>
        </el-table-column>
        <el-table-column label="资产编号" min-width="120" show-overflow-tooltip>
          <template #default="scope">{{ asDevice(scope.row).assetNo || "—" }}</template>
        </el-table-column>
        <el-table-column label="注册时间" width="170">
          <template #default="scope">{{ formatDateTime(asDevice(scope.row).registeredAt) }}</template>
        </el-table-column>
        <el-table-column label="最后心跳" width="170">
          <template #default="scope">{{ formatDateTime(asDevice(scope.row).lastSeenAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="340" fixed="right">
          <template #default="scope">
            <el-button type="primary" link @click="handleEdit(asDevice(scope.row))">
              编辑归属
            </el-button>
            <el-button
              v-if="canPutDevice"
              type="primary"
              link
              :loading="heartbeatBusyId === asDevice(scope.row).id"
              @click="handleSimulateHeartbeat(asDevice(scope.row))"
            >
              模拟心跳
            </el-button>
            <el-button
              v-if="asDevice(scope.row).status === 'ACTIVE'"
              type="warning"
              link
              :loading="busyId === asDevice(scope.row).id"
              @click="handleDisable(asDevice(scope.row))"
            >
              禁用
            </el-button>
            <el-button
              v-if="asDevice(scope.row).status === 'DISABLED'"
              type="success"
              link
              :loading="busyId === asDevice(scope.row).id"
              @click="handleEnable(asDevice(scope.row))"
            >
              启用
            </el-button>
            <el-button
              v-if="asDevice(scope.row).status !== 'RETIRED'"
              type="info"
              link
              :loading="busyId === asDevice(scope.row).id"
              @click="handleRetire(asDevice(scope.row))"
            >
              退役
            </el-button>
            <el-button
              type="danger"
              link
              :loading="busyId === asDevice(scope.row).id"
              @click="handleDelete(asDevice(scope.row))"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <span class="text-muted">暂无设备数据。</span>
        </template>
      </el-table>
      <div class="page__pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="total"
          :page-sizes="PAGE_SIZES"
          background
          layout="total, sizes, prev, pager, next, jumper"
        />
      </div>
    </el-card>

    <DeviceEditDialog v-model="editVisible" :device="editingDevice" @saved="loadDevices" />
  </div>
</template>

<style scoped>
.devices__keyword {
  width: 320px;
}

.devices__filter {
  width: 150px;
}
</style>
