<script setup lang="ts">
/**
 * 注册令牌页（见 002 spec §6.3、AC-01~AC-10、AC-45~AC-46）。
 * 列表仅展示派生状态/次数/到期/预绑分组，绝不含明文或哈希；
 * 明文注册令牌与设备令牌分别由 TokenCreateDialog / SimulateRegisterDialog 本地一次性展示。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { computed, onMounted, ref } from "vue"
import { useRouter } from "vue-router"

import SimulateRegisterDialog from "@/modules/device/components/SimulateRegisterDialog.vue"
import TokenCreateDialog from "@/modules/device/components/TokenCreateDialog.vue"
import { listDeviceGroups } from "@/modules/device/api/groups"
import { listEnrollmentTokens, revokeEnrollmentToken } from "@/modules/device/api/tokens"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem, EnrollmentTokenItem, EnrollmentTokenStatus } from "@/shared/types"

type TagType = "success" | "warning" | "danger" | "info"

const STATUS_LABELS: Record<EnrollmentTokenStatus, string> = {
  ACTIVE: "有效",
  EXHAUSTED: "已用尽",
  EXPIRED: "已过期",
  REVOKED: "已吊销",
}

const STATUS_TAG_TYPES: Record<EnrollmentTokenStatus, TagType> = {
  ACTIVE: "success",
  EXHAUSTED: "warning",
  EXPIRED: "info",
  REVOKED: "danger",
}

const router = useRouter()
const loading = ref(false)
const busyId = ref<number | null>(null)
const tokens = ref<EnrollmentTokenItem[]>([])
const groups = ref<DeviceGroupItem[]>([])
const createVisible = ref(false)
const simulateVisible = ref(false)
const simulateToken = ref<EnrollmentTokenItem | null>(null)

const groupNameMap = computed(() => new Map(groups.value.map((group) => [group.id, group.name])))

function groupNames(ids: number[] | undefined): string {
  if (!ids || ids.length === 0) {
    return "—"
  }
  return ids.map((id) => groupNameMap.value.get(id) ?? `#${id}`).join("、")
}

async function loadTokens(): Promise<void> {
  loading.value = true
  try {
    tokens.value = await listEnrollmentTokens()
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

onMounted(() => {
  void Promise.all([loadTokens(), loadGroups()])
})

async function handleRevoke(row: EnrollmentTokenItem): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认吊销注册令牌「${row.name}」？吊销后不可撤销，且不可再用于设备注册。`,
      "吊销注册令牌",
      { type: "warning", confirmButtonText: "确定", cancelButtonText: "取消" },
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    await revokeEnrollmentToken(row.id)
    ElMessage.success("注册令牌已吊销")
    await loadTokens()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}

function handleSimulate(row: EnrollmentTokenItem): void {
  simulateToken.value = row
  simulateVisible.value = true
}

function handleGoDevices(): void {
  void router.push("/devices")
}
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <span class="text-muted">明文注册令牌仅在创建时展示一次，列表不保存明文或哈希。</span>
      </div>
      <el-button type="primary" @click="createVisible = true">创建注册令牌</el-button>
    </div>

    <el-card class="page__card" shadow="never">
      <el-table :data="tokens" v-loading="loading" border stripe>
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column label="派生状态" width="110">
          <template #default="scope">
            <el-tag :type="STATUS_TAG_TYPES[(scope.row as EnrollmentTokenItem).status]" size="small">
              {{ STATUS_LABELS[(scope.row as EnrollmentTokenItem).status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="已用 / 最大次数" width="140">
          <template #default="scope">
            {{ (scope.row as EnrollmentTokenItem).usedCount }} / {{ (scope.row as EnrollmentTokenItem).maxUses }}
          </template>
        </el-table-column>
        <el-table-column label="到期时间" width="170">
          <template #default="scope">
            {{ formatDateTime((scope.row as EnrollmentTokenItem).expiresAt) }}
          </template>
        </el-table-column>
        <el-table-column label="预绑分组" min-width="180" show-overflow-tooltip>
          <template #default="scope">
            {{ groupNames((scope.row as EnrollmentTokenItem).groupIds) }}
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="scope">
            {{ formatDateTime((scope.row as EnrollmentTokenItem).createdAt) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="scope">
            <el-button
              type="primary"
              link
              :disabled="(scope.row as EnrollmentTokenItem).status === 'REVOKED'"
              @click="handleSimulate(scope.row as EnrollmentTokenItem)"
            >
              模拟注册
            </el-button>
            <el-button
              type="danger"
              link
              :loading="busyId === (scope.row as EnrollmentTokenItem).id"
              :disabled="(scope.row as EnrollmentTokenItem).status === 'REVOKED'"
              @click="handleRevoke(scope.row as EnrollmentTokenItem)"
            >
              吊销
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <span class="text-muted">暂无注册令牌，点击右上角「创建注册令牌」开始。</span>
        </template>
      </el-table>
    </el-card>

    <TokenCreateDialog v-model="createVisible" :groups="groups" @created="loadTokens" />
    <SimulateRegisterDialog
      v-if="simulateToken"
      v-model="simulateVisible"
      :token-id="simulateToken.id"
      :token-name="simulateToken.name"
      @registered="loadTokens"
      @go-devices="handleGoDevices"
    />
  </div>
</template>
