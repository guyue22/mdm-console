<script setup lang="ts">
/**
 * 分组成员管理弹窗（见 002 spec AC-31~AC-33、AC-48）。
 * 从设备清单勾选加入/移出：批量加入走 POST /api/device-groups/{id}/members，
 * 移出逐个走 DELETE /api/device-groups/{id}/members/{deviceId}。
 */
import { ElMessage } from "element-plus"
import { ref, watch } from "vue"

import { listDevices } from "@/modules/device/api/devices"
import { addGroupMembers, removeGroupMember } from "@/modules/device/api/groups"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem, DeviceItem } from "@/shared/types"

interface TransferOption {
  key: number
  label: string
}

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ group: DeviceGroupItem | null }>()
const emit = defineEmits<{ (e: "changed"): void }>()

const loading = ref(false)
const submitting = ref(false)
const transferData = ref<TransferOption[]>([])
const selectedKeys = ref<Array<string | number>>([])
const initialMemberIds = ref<number[]>([])

async function fetchAllDevices(groupId?: number): Promise<DeviceItem[]> {
  const items: DeviceItem[] = []
  const size = 100
  let page = 1
  for (;;) {
    const result = await listDevices({ page, size, groupId })
    items.push(...result.items)
    if (items.length >= result.total || result.items.length === 0) {
      break
    }
    page += 1
  }
  return items
}

async function loadData(): Promise<void> {
  // 父组件 v-if 挂载时 visible 已为 true：immediate watch 在挂载时直接触发首次加载；
  // 此处在 group 缺失或加载中时直接返回，避免空跑与并发重复请求。
  if (!props.group || loading.value) {
    return
  }
  loading.value = true
  try {
    const [all, members] = await Promise.all([
      fetchAllDevices(),
      fetchAllDevices(props.group.id),
    ])
    initialMemberIds.value = members.map((item) => item.id)
    transferData.value = all.map((item) => ({
      key: item.id,
      label: `${item.deviceId}（${item.status}）`,
    }))
    selectedKeys.value = [...initialMemberIds.value]
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

// immediate: 父组件 v-if 首次挂载时 visible 已是 true，无 immediate 会漏掉首开加载（002 AC-48 P1）
watch(
  visible,
  (next) => {
    if (next) {
      void loadData()
    }
  },
  { immediate: true },
)

async function handleSave(): Promise<void> {
  if (!props.group || submitting.value) {
    return
  }
  const current = selectedKeys.value.map(Number)
  const added = current.filter((id) => !initialMemberIds.value.includes(id))
  const removed = initialMemberIds.value.filter((id) => !current.includes(id))
  if (added.length === 0 && removed.length === 0) {
    visible.value = false
    return
  }
  submitting.value = true
  try {
    if (added.length > 0) {
      await addGroupMembers(props.group.id, { deviceIds: added })
    }
    for (const deviceId of removed) {
      await removeGroupMember(props.group.id, deviceId)
    }
    ElMessage.success("分组成员已更新")
    emit("changed")
    visible.value = false
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
    await loadData()
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="`成员管理 · ${props.group?.name ?? ''}`"
    width="760px"
    :close-on-click-modal="false"
    append-to-body
  >
    <el-transfer
      v-model="selectedKeys"
      v-loading="loading"
      :data="transferData"
      :props="{ key: 'key', label: 'label' }"
      :titles="['候选设备', '组内成员']"
      :button-texts="['移出', '加入']"
      filterable
      filter-placeholder="搜索设备标识"
      class="members-transfer"
    />
    <p class="text-muted">加入与移出即时生效；一个设备可同时属于多个分组。</p>
    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" :disabled="loading" @click="handleSave">
        保存成员
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.members-transfer {
  justify-content: center;
}
</style>
