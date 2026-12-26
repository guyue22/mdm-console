<script setup lang="ts">
/**
 * 设备列表页（见 002 spec §6.3、AC-21~AC-28、AC-47）。
 * 分页 / keyword / 分组 / 状态筛选；表格展示核心字段 + 归属/资产字段 + 状态；
 * 行操作：编辑归属、禁用/启用、退役、删除（除启用外均二次确认）。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { onMounted, ref, watch } from "vue"

import DeviceEditDialog from "@/modules/device/components/DeviceEditDialog.vue"
import {
  deleteDevice,
  disableDevice,
  enableDevice,
  listDevices,
  retireDevice,
} from "@/modules/device/api/devices"
import { listDeviceGroups } from "@/modules/device/api/groups"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem, DeviceItem, DeviceStatus } from "@/shared/types"

type TagType = "success" | "warning" | "info"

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

const keyword = ref("")
const groupId = ref<number | undefined>(undefined)
const status = ref<DeviceStatus | undefined>(undefined)
const page = ref(1)
const size = ref(DEFAULT_PAGE_SIZE)
const total = ref(0)
const loading = ref(false)
const busyId = ref<number | null>(null)
const rows = ref<DeviceItem[]>([])
const groups = ref<DeviceGroupItem[]>([])
const editVisible = ref(false)
const editingDevice = ref<DeviceItem | null>(null)

function asDevice(row: unknown): DeviceItem {
  return row as DeviceItem
}

async function loadDevices(): Promise<void> {
  loading.value = true
  try {
    const result = await listDevices({
      page: page.value,
      size: size.value,
      keyword: keyword.value.trim() || undefined,
      groupId: groupId.value,
      status: status.value,
    })
    rows.value = result.items
    total.value = result.total
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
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

onMounted(() => {
  void Promise.all([loadDevices(), loadGroups()])
})

function handleSearch(): void {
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
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="scope">
            <el-button type="primary" link @click="handleEdit(asDevice(scope.row))">
              编辑归属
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
