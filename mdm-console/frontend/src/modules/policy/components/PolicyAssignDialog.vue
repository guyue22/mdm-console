<script setup lang="ts">
/**
 * 策略分配对话框（见 004 spec §6.3、AC-49）。
 * 两个页签：按分组（listDeviceGroups 多选）与按设备（listDevices 搜索 + 勾选，展示在线/已分配 tag）。
 * 保存分别调 POST /api/policies/{id}/assignments（批量幂等，已分配目标禁选）；
 * 下方展示策略当前 assignments 并支持逐条移除（DELETE .../assignments/{assignmentId}）。
 */
import { ElMessage } from "element-plus"
import type { TableInstance } from "element-plus"
import { computed, ref, watch } from "vue"

import { listDevices } from "@/modules/device/api/devices"
import { listDeviceGroups } from "@/modules/device/api/groups"
import {
  addPolicyAssignments,
  getPolicy,
  removePolicyAssignment,
} from "@/modules/policy/api/policies"
import { toErrorMessage } from "@/shared/http"
import type {
  DeviceGroupItem,
  DeviceItem,
  PolicyAssignmentItem,
  PolicyAssignmentTargetType,
} from "@/shared/types"

const TARGET_LABELS: Record<PolicyAssignmentTargetType, string> = {
  GROUP: "分组",
  DEVICE: "设备",
}

const DEVICE_PAGE_SIZES = [10, 20, 50]

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ policyId: number; policyName: string }>()
const emit = defineEmits<{ (e: "changed"): void }>()

const activeTab = ref<PolicyAssignmentTargetType>("GROUP")
const loading = ref(false)
const submitting = ref(false)
const removingId = ref<number | null>(null)
const assignments = ref<PolicyAssignmentItem[]>([])
const groups = ref<DeviceGroupItem[]>([])
const selectedGroupIds = ref<number[]>([])
const deviceTableRef = ref<TableInstance>()
const devices = ref<DeviceItem[]>([])
const deviceTotal = ref(0)
const devicePage = ref(1)
const deviceSize = ref(10)
const deviceKeyword = ref("")
const deviceLoading = ref(false)
const selectedDeviceIds = ref<number[]>([])

const assignedGroupIds = computed(
  () =>
    new Set(
      assignments.value
        .filter((item) => item.targetType === "GROUP")
        .map((item) => item.targetId),
    ),
)
const assignedDeviceIds = computed(
  () =>
    new Set(
      assignments.value
        .filter((item) => item.targetType === "DEVICE")
        .map((item) => item.targetId),
    ),
)

async function loadAssignments(): Promise<void> {
  const detail = await getPolicy(props.policyId)
  assignments.value = detail.assignments
}

async function loadGroups(): Promise<void> {
  groups.value = await listDeviceGroups()
}

async function loadDevices(): Promise<void> {
  deviceLoading.value = true
  try {
    const result = await listDevices({
      page: devicePage.value,
      size: deviceSize.value,
      keyword: deviceKeyword.value.trim() || undefined,
    })
    devices.value = result.items
    deviceTotal.value = result.total
    selectedDeviceIds.value = []
    deviceTableRef.value?.clearSelection()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    deviceLoading.value = false
  }
}

async function loadAll(): Promise<void> {
  if (loading.value) {
    return
  }
  loading.value = true
  try {
    await Promise.all([loadAssignments(), loadGroups(), loadDevices()])
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

// immediate：父组件 v-if 挂载时 visible 已为 true，需在挂载即加载
watch(
  visible,
  (next) => {
    if (!next) {
      return
    }
    activeTab.value = "GROUP"
    selectedGroupIds.value = []
    selectedDeviceIds.value = []
    deviceKeyword.value = ""
    devicePage.value = 1
    void loadAll()
  },
  { immediate: true },
)

watch([devicePage, deviceSize], () => {
  void loadDevices()
})

function deviceModelText(device: DeviceItem): string {
  return [device.brand, device.model].filter(Boolean).join(" ") || "—"
}

function deviceSelectable(row: unknown): boolean {
  return !assignedDeviceIds.value.has((row as DeviceItem).id)
}

function deviceRowClass(payload: { row: unknown; rowIndex: number }): string {
  return assignedDeviceIds.value.has((payload.row as DeviceItem).id)
    ? "policy-assign__row--assigned"
    : ""
}

function handleDeviceSelectionChange(selection: unknown[]): void {
  selectedDeviceIds.value = selection.map((item) => (item as DeviceItem).id)
}

function handleDeviceSearch(): void {
  if (devicePage.value === 1) {
    void loadDevices()
    return
  }
  devicePage.value = 1
}

async function submitAssignment(
  targetType: PolicyAssignmentTargetType,
  targetIds: number[],
): Promise<void> {
  if (targetIds.length === 0) {
    ElMessage.warning(targetType === "GROUP" ? "请先勾选要分配的分组" : "请先勾选要分配的设备")
    return
  }
  if (submitting.value) {
    return
  }
  submitting.value = true
  try {
    assignments.value = await addPolicyAssignments(props.policyId, { targetType, targetIds })
    if (targetType === "GROUP") {
      selectedGroupIds.value = []
    } else {
      selectedDeviceIds.value = []
      deviceTableRef.value?.clearSelection()
    }
    ElMessage.success("分配已保存")
    emit("changed")
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    submitting.value = false
  }
}

function handleAssignGroups(): void {
  void submitAssignment("GROUP", [...selectedGroupIds.value])
}

function handleAssignDevices(): void {
  void submitAssignment("DEVICE", [...selectedDeviceIds.value])
}

async function handleRemove(item: PolicyAssignmentItem): Promise<void> {
  if (removingId.value !== null) {
    return
  }
  removingId.value = item.id
  try {
    await removePolicyAssignment(props.policyId, item.id)
    ElMessage.success("分配已移除")
    await loadAssignments()
    emit("changed")
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    removingId.value = null
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="`分配策略 · ${props.policyName}`"
    width="880px"
    :close-on-click-modal="false"
    append-to-body
  >
    <div v-loading="loading" class="policy-assign">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="按分组分配" name="GROUP">
          <div class="policy-assign__pane">
            <p class="text-muted">
              勾选分组后批量分配；已分配的分组不可重复勾选（重复分配后端幂等不报错）。
            </p>
            <el-checkbox-group v-model="selectedGroupIds" class="policy-assign__groups">
              <el-checkbox
                v-for="group in groups"
                :key="group.id"
                :value="group.id"
                :disabled="assignedGroupIds.has(group.id)"
              >
                {{ group.name }}
                <span class="text-muted">（{{ group.memberCount }} 台）</span>
                <el-tag
                  v-if="assignedGroupIds.has(group.id)"
                  size="small"
                  type="success"
                  effect="plain"
                >
                  已分配
                </el-tag>
              </el-checkbox>
            </el-checkbox-group>
            <el-empty
              v-if="!loading && groups.length === 0"
              description="暂无分组，请先在「分组管理」创建"
              :image-size="60"
            />
          </div>
        </el-tab-pane>

        <el-tab-pane label="按设备分配" name="DEVICE">
          <div class="policy-assign__pane">
            <div class="policy-assign__search">
              <el-input
                v-model="deviceKeyword"
                placeholder="设备标识 / 序列号 / 品牌 / 型号"
                clearable
                class="policy-assign__keyword"
                @keyup.enter="handleDeviceSearch"
              />
              <el-button type="primary" @click="handleDeviceSearch">搜索</el-button>
            </div>
            <el-table
              ref="deviceTableRef"
              :data="devices"
              v-loading="deviceLoading"
              size="small"
              border
              :row-class-name="deviceRowClass"
              @selection-change="handleDeviceSelectionChange"
            >
              <el-table-column type="selection" width="44" :selectable="deviceSelectable" />
              <el-table-column label="设备标识" min-width="170" show-overflow-tooltip>
                <template #default="scope">
                  {{ (scope.row as DeviceItem).deviceId }}
                </template>
              </el-table-column>
              <el-table-column label="品牌 / 型号" min-width="150" show-overflow-tooltip>
                <template #default="scope">
                  {{ deviceModelText(scope.row as DeviceItem) }}
                </template>
              </el-table-column>
              <el-table-column label="在线" width="80" align="center">
                <template #default="scope">
                  <el-tag
                    size="small"
                    :type="(scope.row as DeviceItem).online === true ? 'success' : 'info'"
                  >
                    {{ (scope.row as DeviceItem).online === true ? "在线" : "离线" }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="分配状态" width="94" align="center">
                <template #default="scope">
                  <el-tag
                    size="small"
                    effect="plain"
                    :type="
                      assignedDeviceIds.has((scope.row as DeviceItem).id) ? 'success' : 'info'
                    "
                  >
                    {{ assignedDeviceIds.has((scope.row as DeviceItem).id) ? "已分配" : "未分配" }}
                  </el-tag>
                </template>
              </el-table-column>
              <template #empty>
                <span class="text-muted">暂无设备数据。</span>
              </template>
            </el-table>
            <div class="policy-assign__pagination">
              <el-pagination
                v-model:current-page="devicePage"
                v-model:page-size="deviceSize"
                :total="deviceTotal"
                :page-sizes="DEVICE_PAGE_SIZES"
                layout="total, sizes, prev, pager, next"
                small
                background
              />
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>

      <div class="policy-assign__current">
        <div class="policy-assign__current-title">当前分配（{{ assignments.length }}）</div>
        <el-table :data="assignments" size="small" border>
          <el-table-column label="目标类型" width="90" align="center">
            <template #default="scope">
              {{ TARGET_LABELS[(scope.row as PolicyAssignmentItem).targetType] }}
            </template>
          </el-table-column>
          <el-table-column label="目标名称" min-width="220" show-overflow-tooltip>
            <template #default="scope">
              {{ (scope.row as PolicyAssignmentItem).targetName }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="90" align="center">
            <template #default="scope">
              <el-button
                type="danger"
                link
                :loading="removingId === (scope.row as PolicyAssignmentItem).id"
                @click="handleRemove(scope.row as PolicyAssignmentItem)"
              >
                移除
              </el-button>
            </template>
          </el-table-column>
          <template #empty>
            <span class="text-muted">尚未分配任何分组或设备。</span>
          </template>
        </el-table>
      </div>
    </div>
    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">关闭</el-button>
      <el-button
        v-if="activeTab === 'GROUP'"
        type="primary"
        :loading="submitting"
        @click="handleAssignGroups"
      >
        分配所选分组
      </el-button>
      <el-button v-else type="primary" :loading="submitting" @click="handleAssignDevices">
        分配所选设备
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.policy-assign {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.policy-assign__pane {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.policy-assign__groups {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 260px;
  overflow: auto;
  padding: 4px 2px;
}

.policy-assign__search {
  display: flex;
  align-items: center;
  gap: 8px;
}

.policy-assign__keyword {
  width: 300px;
}

.policy-assign__pagination {
  display: flex;
  justify-content: flex-end;
}

.policy-assign__current {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.policy-assign__current-title {
  font-size: 13px;
  font-weight: 600;
}

/* 已分配设备行置灰，提示不可重复勾选 */
:deep(.policy-assign__row--assigned) {
  background-color: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
}
</style>
