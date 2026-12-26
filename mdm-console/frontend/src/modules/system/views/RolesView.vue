<script setup lang="ts">
/**
 * 角色管理（见 001 spec §9.5、AC-62）。
 * 内置管理员角色：不可编辑、不可删除（按钮禁用 + 提示）；默认角色：可编辑、不可删除。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { computed, onMounted, reactive, ref } from "vue"

import { listPermissions } from "@/modules/system/api/permissions"
import { toErrorMessage } from "@/shared/http"
import { createRole, deleteRole, listRoles, updateRole } from "@/modules/system/api/roles"
import PermissionTree from "@/modules/system/components/PermissionTree.vue"
import type { PermissionGroup, RoleItem } from "@/shared/types"
import { formatDateTime } from "@/shared/format"
import { ROLE_DESCRIPTION_MAX_LENGTH, ROLE_NAME_MAX_LENGTH } from "@/shared/validators"

const roles = ref<RoleItem[]>([])
const groups = ref<PermissionGroup[]>([])
const loading = ref(false)
const saving = ref(false)
const permissionLoading = ref(false)

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const dialogTitle = computed(() => (editingId.value === null ? "新增角色" : "编辑角色"))

const formRef = ref<FormInstance>()
const form = reactive({
  name: "",
  description: "",
  permissions: [] as string[],
})

const rules: FormRules = {
  name: [
    { required: true, message: "请输入角色名称", trigger: "blur" },
    { max: ROLE_NAME_MAX_LENGTH, message: `角色名称不超过 ${ROLE_NAME_MAX_LENGTH} 个字符`, trigger: "blur" },
  ],
  description: [
    {
      max: ROLE_DESCRIPTION_MAX_LENGTH,
      message: `角色描述不超过 ${ROLE_DESCRIPTION_MAX_LENGTH} 个字符`,
      trigger: "blur",
    },
  ],
}

/** el-table 作用域插槽传出的 row 类型为 any，统一在此收窄，避免模板里散落 any */
function asRole(row: unknown): RoleItem {
  return row as RoleItem
}

function isAdminRole(row: unknown): boolean {
  return asRole(row).isAdmin === true
}

function deleteDisabled(row: unknown): boolean {
  const role = asRole(row)
  return role.isAdmin === true || role.isDefault === true
}

function deleteTooltip(row: unknown): string {
  return isAdminRole(row) ? "内置管理员角色不可删除" : "内置默认角色不可删除"
}

function roleTags(role: RoleItem): string[] {
  const tags: string[] = []
  if (role.isAdmin) {
    tags.push("管理员")
  }
  if (role.isDefault) {
    tags.push("默认")
  }
  if (role.isBuiltin && !role.isAdmin && !role.isDefault) {
    tags.push("内置")
  }
  return tags
}

async function loadRoles(): Promise<void> {
  loading.value = true
  try {
    roles.value = await listRoles()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

async function loadPermissions(): Promise<void> {
  permissionLoading.value = true
  try {
    groups.value = await listPermissions()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    permissionLoading.value = false
  }
}

function resetForm(): void {
  form.name = ""
  form.description = ""
  form.permissions = []
  formRef.value?.clearValidate()
}

function openCreate(): void {
  editingId.value = null
  resetForm()
  dialogVisible.value = true
}

function openEdit(role: RoleItem): void {
  if (role.isAdmin) {
    ElMessage.warning("内置管理员角色不可修改")
    return
  }
  editingId.value = role.id
  form.name = role.name
  form.description = role.description ?? ""
  form.permissions = [...role.permissions]
  formRef.value?.clearValidate()
  dialogVisible.value = true
}

async function handleSubmit(): Promise<void> {
  if (!formRef.value || saving.value) {
    return
  }
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  saving.value = true
  const payload = {
    name: form.name.trim(),
    description: form.description.trim(),
    permissions: [...form.permissions],
  }
  try {
    if (editingId.value === null) {
      await createRole(payload)
      ElMessage.success("角色创建成功")
    } else {
      await updateRole(editingId.value, payload)
      ElMessage.success("角色修改成功")
    }
    dialogVisible.value = false
    await loadRoles()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    saving.value = false
  }
}

async function handleDelete(role: RoleItem): Promise<void> {
  if (role.isAdmin || role.isDefault) {
    ElMessage.warning(role.isAdmin ? "内置管理员角色不可删除" : "内置默认角色不可删除")
    return
  }
  try {
    await ElMessageBox.confirm(`确认删除角色「${role.name}」？删除后不可恢复。`, "删除角色", {
      type: "warning",
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    })
  } catch {
    return
  }
  try {
    await deleteRole(role.id)
    ElMessage.success("角色已删除")
    await loadRoles()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  }
}

onMounted(async () => {
  await Promise.all([loadRoles(), loadPermissions()])
})
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <span class="text-muted">共 {{ roles.length }} 个角色；管理员角色始终拥有全部接口权限。</span>
      </div>
      <div class="page__toolbar-left">
        <el-button :loading="loading" @click="loadRoles">刷新</el-button>
        <el-button type="primary" @click="openCreate">新增角色</el-button>
      </div>
    </div>

    <div class="page__card">
      <el-table v-loading="loading" :data="roles" row-key="id" border stripe>
        <el-table-column label="角色名称" min-width="180">
          <template #default="scope">
            <span class="role-name">{{ asRole(scope.row).name }}</span>
            <el-tag
              v-for="tag in roleTags(asRole(scope.row))"
              :key="tag"
              size="small"
              :type="tag === '管理员' ? 'danger' : 'info'"
              effect="plain"
              class="role-tag"
            >
              {{ tag }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="描述" min-width="200">
          <template #default="scope">
            {{ asRole(scope.row).description || "—" }}
          </template>
        </el-table-column>
        <el-table-column label="成员数" width="90" align="center">
          <template #default="scope">{{ asRole(scope.row).memberCount }}</template>
        </el-table-column>
        <el-table-column label="权限数" width="90" align="center">
          <template #default="scope">{{ asRole(scope.row).permissions.length }}</template>
        </el-table-column>
        <el-table-column label="更新时间" width="150">
          <template #default="scope">{{ formatDateTime(asRole(scope.row).updatedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="scope">
            <el-tooltip
              :disabled="!isAdminRole(scope.row)"
              content="内置管理员角色不可修改"
              placement="top"
            >
              <span class="role-action">
                <el-button
                  link
                  type="primary"
                  :disabled="isAdminRole(scope.row)"
                  @click="openEdit(asRole(scope.row))"
                >
                  编辑
                </el-button>
              </span>
            </el-tooltip>
            <el-tooltip
              :disabled="!deleteDisabled(scope.row)"
              :content="deleteTooltip(scope.row)"
              placement="top"
            >
              <span class="role-action">
                <el-button
                  link
                  type="danger"
                  :disabled="deleteDisabled(scope.row)"
                  @click="handleDelete(asRole(scope.row))"
                >
                  删除
                </el-button>
              </span>
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="720px"
      :close-on-click-modal="false"
      @closed="resetForm"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px" @submit.prevent>
        <el-form-item label="角色名称" prop="name">
          <el-input
            v-model="form.name"
            :maxlength="ROLE_NAME_MAX_LENGTH"
            show-word-limit
            placeholder="请输入角色名称"
          />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            :maxlength="ROLE_DESCRIPTION_MAX_LENGTH"
            show-word-limit
            placeholder="选填，说明该角色的用途"
          />
        </el-form-item>
        <el-form-item label="接口权限">
          <div v-loading="permissionLoading" class="role-permission">
            <PermissionTree v-model="form.permissions" :groups="groups" />
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSubmit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.role-name {
  font-weight: 500;
}

.role-tag {
  margin-left: 6px;
}

.role-action {
  display: inline-block;
  margin-right: 4px;
}

.role-permission {
  width: 100%;
}
</style>
