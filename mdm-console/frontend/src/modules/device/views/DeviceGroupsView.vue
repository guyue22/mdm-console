<script setup lang="ts">
/**
 * 设备分组管理页（见 002 spec §6.3、AC-29~AC-36、AC-48）。
 * 分组 CRUD + 成员管理弹窗；ruleJson 显示为高级/预留字段并提示「预留，当前不生效」。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { onMounted, reactive, ref, watch } from "vue"

import GroupMembersDialog from "@/modules/device/components/GroupMembersDialog.vue"
import {
  createDeviceGroup,
  deleteDeviceGroup,
  listDeviceGroups,
  updateDeviceGroup,
} from "@/modules/device/api/groups"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem, DeviceGroupPayload } from "@/shared/types"

const RULE_JSON_MAX_BYTES = 4096

const keyword = ref("")
const loading = ref(false)
const busyId = ref<number | null>(null)
const rows = ref<DeviceGroupItem[]>([])

const editorVisible = ref(false)
const editorSubmitting = ref(false)
const editingGroup = ref<DeviceGroupItem | null>(null)
const formRef = ref<FormInstance>()
const form = reactive({ name: "", description: "", ruleJson: "" })

const membersVisible = ref(false)
const membersGroup = ref<DeviceGroupItem | null>(null)

function asGroup(row: unknown): DeviceGroupItem {
  return row as DeviceGroupItem
}

function validateRuleJson(_rule: unknown, value: string, callback: (error?: string | Error) => void): void {
  const trimmed = value.trim()
  if (!trimmed) {
    callback()
    return
  }
  if (new TextEncoder().encode(trimmed).length > RULE_JSON_MAX_BYTES) {
    callback(new Error(`规则 JSON 不得超过 ${RULE_JSON_MAX_BYTES} 字节`))
    return
  }
  try {
    JSON.parse(trimmed)
  } catch {
    callback(new Error("规则 JSON 格式不合法"))
    return
  }
  callback()
}

const rules: FormRules = {
  name: [
    { required: true, message: "请输入分组名称", trigger: "blur" },
    { min: 1, max: 64, message: "分组名称需 1–64 个字符", trigger: "blur" },
  ],
  description: [{ max: 200, message: "说明不得超过 200 个字符", trigger: "blur" }],
  ruleJson: [{ validator: validateRuleJson, trigger: "blur" }],
}

async function loadGroups(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listDeviceGroups(keyword.value.trim() || undefined)
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadGroups()
})

function handleSearch(): void {
  void loadGroups()
}

function handleReset(): void {
  keyword.value = ""
  void loadGroups()
}

function openCreate(): void {
  editingGroup.value = null
  form.name = ""
  form.description = ""
  form.ruleJson = ""
  formRef.value?.clearValidate()
  editorVisible.value = true
}

function openEdit(row: DeviceGroupItem): void {
  editingGroup.value = row
  form.name = row.name
  form.description = row.description ?? ""
  form.ruleJson = row.ruleJson ?? ""
  formRef.value?.clearValidate()
  editorVisible.value = true
}

watch(editorVisible, (next) => {
  if (!next) {
    formRef.value?.clearValidate()
  }
})

async function handleSave(): Promise<void> {
  if (!formRef.value || editorSubmitting.value) {
    return
  }
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  const payload: DeviceGroupPayload = {
    name: form.name.trim(),
    description: form.description.trim() || null,
    ruleJson: form.ruleJson.trim() || null,
  }
  editorSubmitting.value = true
  try {
    if (editingGroup.value) {
      await updateDeviceGroup(editingGroup.value.id, payload)
      ElMessage.success("分组已更新")
    } else {
      await createDeviceGroup(payload)
      ElMessage.success("分组已创建")
    }
    editorVisible.value = false
    await loadGroups()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    editorSubmitting.value = false
  }
}

async function handleDelete(row: DeviceGroupItem): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认删除分组「${row.name}」？仅允许删除无成员分组，删除后不可恢复。`,
      "删除分组",
      { type: "warning", confirmButtonText: "确定", cancelButtonText: "取消" },
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    await deleteDeviceGroup(row.id)
    ElMessage.success("分组已删除")
    await loadGroups()
  } catch (error) {
    // 后端 1006「该分组下仍有设备，无法删除」等文案原样展示
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}

function handleMembers(row: DeviceGroupItem): void {
  membersGroup.value = row
  membersVisible.value = true
}
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <el-input
          v-model="keyword"
          placeholder="分组名称"
          clearable
          class="groups__keyword"
          @keyup.enter="handleSearch"
        />
        <el-button type="primary" @click="handleSearch">搜索</el-button>
        <el-button @click="handleReset">重置</el-button>
      </div>
      <el-button type="primary" @click="openCreate">新建分组</el-button>
    </div>

    <el-card class="page__card" shadow="never">
      <el-table :data="rows" v-loading="loading" border stripe>
        <el-table-column prop="name" label="分组名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip>
          <template #default="scope">{{ asGroup(scope.row).description || "—" }}</template>
        </el-table-column>
        <el-table-column prop="memberCount" label="成员数" width="100" />
        <el-table-column label="规则 JSON" width="160">
          <template #default="scope">
            <span class="text-muted">
              {{ asGroup(scope.row).ruleJson ? "已配置（预留，当前不生效）" : "—" }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="scope">{{ formatDateTime(asGroup(scope.row).createdAt) }}</template>
        </el-table-column>
        <el-table-column label="更新时间" width="170">
          <template #default="scope">{{ formatDateTime(asGroup(scope.row).updatedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="scope">
            <el-button type="primary" link @click="openEdit(asGroup(scope.row))">编辑</el-button>
            <el-button type="primary" link @click="handleMembers(asGroup(scope.row))">
              成员管理
            </el-button>
            <el-button
              type="danger"
              link
              :loading="busyId === asGroup(scope.row).id"
              @click="handleDelete(asGroup(scope.row))"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <span class="text-muted">暂无设备分组，点击右上角「新建分组」创建。</span>
        </template>
      </el-table>
    </el-card>

    <el-dialog
      v-model="editorVisible"
      :title="editingGroup ? '编辑分组' : '新建分组'"
      width="520px"
      :close-on-click-modal="false"
      append-to-body
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px" @submit.prevent>
        <el-form-item label="分组名称" prop="name">
          <el-input v-model="form.name" maxlength="64" placeholder="请输入分组名称（1–64 字符）" />
        </el-form-item>
        <el-form-item label="说明" prop="description">
          <el-input v-model="form.description" maxlength="200" placeholder="可选，最多 200 字符" />
        </el-form-item>
        <el-form-item label="规则 JSON" prop="ruleJson">
          <el-input
            v-model="form.ruleJson"
            type="textarea"
            :rows="4"
            placeholder='可选，合法 JSON，如 {"os":"android"}'
          />
          <div class="text-muted groups__hint">预留，当前不生效（仅保存合法 JSON，≤4096 字节）。</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="editorSubmitting" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="editorSubmitting" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>

    <GroupMembersDialog
      v-if="membersGroup"
      v-model="membersVisible"
      :group="membersGroup"
      @changed="loadGroups"
    />
  </div>
</template>

<style scoped>
.groups__keyword {
  width: 240px;
}

.groups__hint {
  margin-top: 4px;
}
</style>
