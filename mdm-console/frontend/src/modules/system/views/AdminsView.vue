<script setup lang="ts">
/**
 * 账号（管理员）管理（见 001 spec §9.3、AC-60~AC-64）。
 * 列出/搜索/分页 + 新增（密码 CREATE_ADMIN 信封）+ 编辑显示名 + 改绑角色 + 重置密码（RESET_PASSWORD 信封）
 * + 解锁 + 重置 TOTP + 启用/禁用 + 删除（危险操作均二次确认）。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { computed, onMounted, reactive, ref, watch } from "vue"

import {
  bindRole,
  createAdmin,
  deleteAdmin,
  disableAdmin,
  enableAdmin,
  listAdmins,
  resetPassword,
  resetTotp,
  unlockAdmin,
  updateAdmin,
} from "@/modules/system/api/admins"
import { toErrorMessage } from "@/shared/http"
import { listRoles } from "@/modules/system/api/roles"
import type { AdminItem, RoleItem } from "@/shared/types"
import { encryptCredential, withCredentialRetry } from "@/shared/crypto"
import { formatDateTime } from "@/shared/format"
import {
  DISPLAY_NAME_MAX_LENGTH,
  USERNAME_MAX_LENGTH,
  validatePasswordRule,
  validateUsernameRule,
  type ValidatorCallback,
} from "@/shared/validators"

type AdminAction =
  | "edit"
  | "bindRole"
  | "resetPassword"
  | "unlock"
  | "resetTotp"
  | "enable"
  | "disable"
  | "delete"

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZES = [10, 20, 50, 100]

// ---------- 列表 ----------
const keyword = ref("")
const page = ref(1)
const size = ref(DEFAULT_PAGE_SIZE)
const total = ref(0)
const loading = ref(false)
const rows = ref<AdminItem[]>([])
const roles = ref<RoleItem[]>([])
const busyId = ref<number | null>(null)

const defaultRoleId = computed(() => roles.value.find((role) => role.isDefault)?.id)

function asAdmin(row: unknown): AdminItem {
  return row as AdminItem
}

async function loadAdmins(): Promise<void> {
  loading.value = true
  try {
    const result = await listAdmins({
      page: page.value,
      size: size.value,
      keyword: keyword.value.trim() || undefined,
    })
    rows.value = result.items
    total.value = result.total
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

async function loadRoles(): Promise<void> {
  try {
    roles.value = await listRoles()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  }
}

watch([page, size], () => {
  void loadAdmins()
})

function handleSearch(): void {
  if (page.value === 1) {
    void loadAdmins()
    return
  }
  page.value = 1
}

function handleReset(): void {
  keyword.value = ""
  handleSearch()
}

// ---------- 行操作 ----------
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

async function runRowAction(
  row: AdminItem,
  action: () => Promise<unknown>,
  successMessage: string,
): Promise<void> {
  busyId.value = row.id
  try {
    await action()
    ElMessage.success(successMessage)
    await loadAdmins()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}

async function handleUnlock(row: AdminItem): Promise<void> {
  if (!(await confirmAction(`确认解除账号「${row.username}」的登录锁定？`, "解锁账号"))) {
    return
  }
  await runRowAction(row, () => unlockAdmin(row.id), "账号已解锁")
}

async function handleResetTotp(row: AdminItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认重置账号「${row.username}」的动态验证码绑定？重置后该账号下次登录需重新绑定。`,
      "重置 TOTP",
    ))
  ) {
    return
  }
  await runRowAction(row, () => resetTotp(row.id), "动态验证码绑定已重置")
}

async function handleEnable(row: AdminItem): Promise<void> {
  if (!(await confirmAction(`确认启用账号「${row.username}」？`, "启用账号"))) {
    return
  }
  await runRowAction(row, () => enableAdmin(row.id), "账号已启用")
}

async function handleDisable(row: AdminItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认禁用账号「${row.username}」？禁用后该账号将立即无法登录。`,
      "禁用账号",
    ))
  ) {
    return
  }
  await runRowAction(row, () => disableAdmin(row.id), "账号已禁用")
}

async function handleDelete(row: AdminItem): Promise<void> {
  if (
    !(await confirmAction(`确认删除账号「${row.username}」？删除后不可恢复。`, "删除账号"))
  ) {
    return
  }
  await runRowAction(row, () => deleteAdmin(row.id), "账号已删除")
}

function onCommand(command: unknown, row: AdminItem): void {
  const action = String(command) as AdminAction
  switch (action) {
    case "edit":
      openEdit(row)
      break
    case "bindRole":
      openBindRole(row)
      break
    case "resetPassword":
      openResetPassword(row)
      break
    case "unlock":
      void handleUnlock(row)
      break
    case "resetTotp":
      void handleResetTotp(row)
      break
    case "enable":
      void handleEnable(row)
      break
    case "disable":
      void handleDisable(row)
      break
    case "delete":
      void handleDelete(row)
      break
    default:
      break
  }
}

/** el-dropdown 的 command 事件回调入参类型为 any，统一在此收窄 */
function onRowCommand(command: unknown, row: unknown): void {
  onCommand(command, asAdmin(row))
}

// ---------- 新增账号 ----------
const createVisible = ref(false)
const creating = ref(false)
const createFormRef = ref<FormInstance>()
const createForm = reactive({
  username: "",
  displayName: "",
  password: "",
  roleId: undefined as number | undefined,
})

function validateCreatePasswordNotUsername(
  _rule: unknown,
  value: string,
  callback: ValidatorCallback,
): void {
  const username = createForm.username.trim()
  if (value && username && value.toLowerCase() === username.toLowerCase()) {
    callback(new Error("密码不得与用户名相同"))
    return
  }
  callback()
}

function validateRoleSelected(_rule: unknown, value: unknown, callback: ValidatorCallback): void {
  if (typeof value !== "number" || Number.isNaN(value)) {
    callback(new Error("请选择角色"))
    return
  }
  callback()
}

const createRules: FormRules = {
  username: [
    { required: true, message: "请输入用户名", trigger: "blur" },
    { validator: validateUsernameRule, trigger: "blur" },
  ],
  displayName: [
    { required: true, message: "请输入显示名", trigger: "blur" },
    {
      max: DISPLAY_NAME_MAX_LENGTH,
      message: `显示名不超过 ${DISPLAY_NAME_MAX_LENGTH} 个字符`,
      trigger: "blur",
    },
  ],
  password: [
    { required: true, message: "请输入初始密码", trigger: "blur" },
    { validator: validatePasswordRule, trigger: "blur" },
    { validator: validateCreatePasswordNotUsername, trigger: "blur" },
  ],
  roleId: [{ validator: validateRoleSelected, trigger: "change" }],
}

function resetCreateForm(): void {
  createForm.username = ""
  createForm.displayName = ""
  createForm.password = ""
  createForm.roleId = defaultRoleId.value
  createFormRef.value?.clearValidate()
}

function openCreate(): void {
  resetCreateForm()
  createVisible.value = true
}

async function submitCreate(): Promise<void> {
  if (!createFormRef.value || creating.value) {
    return
  }
  const valid = await createFormRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  creating.value = true
  const username = createForm.username.trim()
  const displayName = createForm.displayName.trim()
  const roleId = createForm.roleId
  try {
    await withCredentialRetry(async () => {
      const passwordCipher = await encryptCredential("CREATE_ADMIN", createForm.password)
      return createAdmin({ username, displayName, passwordCipher, roleId })
    })
    ElMessage.success("账号创建成功")
    createVisible.value = false
    resetCreateForm()
    await loadAdmins()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    createForm.password = ""
    creating.value = false
  }
}

// ---------- 编辑显示名 ----------
const editVisible = ref(false)
const editing = ref(false)
const editFormRef = ref<FormInstance>()
const editForm = reactive({
  id: 0,
  username: "",
  displayName: "",
})

const editRules: FormRules = {
  displayName: [
    { required: true, message: "请输入显示名", trigger: "blur" },
    {
      max: DISPLAY_NAME_MAX_LENGTH,
      message: `显示名不超过 ${DISPLAY_NAME_MAX_LENGTH} 个字符`,
      trigger: "blur",
    },
  ],
}

function openEdit(row: AdminItem): void {
  editForm.id = row.id
  editForm.username = row.username
  editForm.displayName = row.displayName
  editFormRef.value?.clearValidate()
  editVisible.value = true
}

async function submitEdit(): Promise<void> {
  if (!editFormRef.value || editing.value) {
    return
  }
  const valid = await editFormRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  editing.value = true
  try {
    await updateAdmin(editForm.id, { displayName: editForm.displayName.trim() })
    ElMessage.success("显示名已更新")
    editVisible.value = false
    await loadAdmins()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    editing.value = false
  }
}

// ---------- 改绑角色 ----------
const roleVisible = ref(false)
const binding = ref(false)
const roleFormRef = ref<FormInstance>()
const roleForm = reactive({
  id: 0,
  username: "",
  roleId: undefined as number | undefined,
})

const roleRules: FormRules = {
  roleId: [{ validator: validateRoleSelected, trigger: "change" }],
}

function openBindRole(row: AdminItem): void {
  roleForm.id = row.id
  roleForm.username = row.username
  roleForm.roleId = row.role?.id
  roleFormRef.value?.clearValidate()
  roleVisible.value = true
}

async function submitBindRole(): Promise<void> {
  if (!roleFormRef.value || binding.value) {
    return
  }
  const valid = await roleFormRef.value.validate().catch(() => false)
  if (!valid || roleForm.roleId === undefined) {
    return
  }
  binding.value = true
  try {
    await bindRole(roleForm.id, { roleId: roleForm.roleId })
    ElMessage.success("角色已改绑，权限即时生效")
    roleVisible.value = false
    await loadAdmins()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    binding.value = false
  }
}

// ---------- 重置密码 ----------
const resetVisible = ref(false)
const resetting = ref(false)
const resetFormRef = ref<FormInstance>()
const resetForm = reactive({
  id: 0,
  username: "",
  password: "",
  confirmPassword: "",
})

function validateResetConfirm(_rule: unknown, value: string, callback: ValidatorCallback): void {
  if (value !== resetForm.password) {
    callback(new Error("两次输入的密码不一致"))
    return
  }
  callback()
}

const resetRules: FormRules = {
  password: [
    { required: true, message: "请输入新密码", trigger: "blur" },
    { validator: validatePasswordRule, trigger: "blur" },
  ],
  confirmPassword: [
    { required: true, message: "请再次输入新密码", trigger: "blur" },
    { validator: validateResetConfirm, trigger: "blur" },
  ],
}

function clearResetPasswords(): void {
  resetForm.password = ""
  resetForm.confirmPassword = ""
}

function openResetPassword(row: AdminItem): void {
  resetForm.id = row.id
  resetForm.username = row.username
  clearResetPasswords()
  resetFormRef.value?.clearValidate()
  resetVisible.value = true
}

async function submitResetPassword(): Promise<void> {
  if (!resetFormRef.value || resetting.value) {
    return
  }
  const valid = await resetFormRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  resetting.value = true
  try {
    await withCredentialRetry(async () => {
      const newPasswordCipher = await encryptCredential("RESET_PASSWORD", resetForm.password)
      return resetPassword(resetForm.id, { newPasswordCipher })
    })
    ElMessage.success("密码已重置，该账号需重新登录")
    resetVisible.value = false
    clearResetPasswords()
    await loadAdmins()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    clearResetPasswords()
    resetting.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadAdmins(), loadRoles()])
})
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <el-input
          v-model="keyword"
          placeholder="用户名 / 显示名"
          clearable
          style="width: 220px"
          @keyup.enter="handleSearch"
        />
        <el-button type="primary" :loading="loading" @click="handleSearch">搜索</el-button>
        <el-button @click="handleReset">重置</el-button>
      </div>
      <div class="page__toolbar-left">
        <el-button @click="loadAdmins">刷新</el-button>
        <el-button type="primary" @click="openCreate">新增账号</el-button>
      </div>
    </div>

    <div class="page__card">
      <el-table v-loading="loading" :data="rows" row-key="id" border stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="username" label="用户名" min-width="130" />
        <el-table-column prop="displayName" label="显示名" min-width="130" />
        <el-table-column label="角色" min-width="180">
          <template #default="scope">
            <el-tag size="small" effect="plain">{{ asAdmin(scope.row).role.name }}</el-tag>
            <el-tag
              v-if="asAdmin(scope.row).role.isAdmin"
              size="small"
              type="danger"
              effect="plain"
              class="cell-tag"
            >
              管理员
            </el-tag>
            <el-tag
              v-if="asAdmin(scope.row).role.isDefault"
              size="small"
              type="info"
              effect="plain"
              class="cell-tag"
            >
              默认
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="scope">
            <el-tag
              size="small"
              :type="asAdmin(scope.row).status === 'ACTIVE' ? 'success' : 'info'"
              effect="plain"
            >
              {{ asAdmin(scope.row).status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="锁定" min-width="160">
          <template #default="scope">
            <el-tag v-if="asAdmin(scope.row).isLocked" size="small" type="danger" effect="plain">
              锁定至 {{ formatDateTime(asAdmin(scope.row).lockedUntil) }}
            </el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column label="TOTP" width="100" align="center">
          <template #default="scope">
            <el-tag
              size="small"
              :type="asAdmin(scope.row).totpBound ? 'success' : 'info'"
              effect="plain"
            >
              {{ asAdmin(scope.row).totpBound ? "已绑定" : "未绑定" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后登录" width="150">
          <template #default="scope">{{ formatDateTime(asAdmin(scope.row).lastLoginAt) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="150">
          <template #default="scope">{{ formatDateTime(asAdmin(scope.row).createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="scope">
            <el-dropdown trigger="click" @command="onRowCommand($event, scope.row)">
              <el-button link type="primary" :loading="busyId === asAdmin(scope.row).id">
                操作
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="edit">编辑显示名</el-dropdown-item>
                  <el-dropdown-item command="bindRole">改绑角色</el-dropdown-item>
                  <el-dropdown-item command="resetPassword">重置密码</el-dropdown-item>
                  <el-dropdown-item v-if="asAdmin(scope.row).isLocked" command="unlock">
                    解锁账号
                  </el-dropdown-item>
                  <el-dropdown-item command="resetTotp">重置 TOTP</el-dropdown-item>
                  <el-dropdown-item
                    v-if="asAdmin(scope.row).status === 'ACTIVE'"
                    command="disable"
                    divided
                  >
                    禁用账号
                  </el-dropdown-item>
                  <el-dropdown-item v-else command="enable" divided>启用账号</el-dropdown-item>
                  <el-dropdown-item command="delete" divided>删除账号</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </el-table-column>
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
    </div>

    <!-- 新增账号 -->
    <el-dialog
      v-model="createVisible"
      title="新增账号"
      width="520px"
      :close-on-click-modal="false"
      @closed="resetCreateForm"
    >
      <el-form ref="createFormRef" :model="createForm" :rules="createRules" label-width="88px" @submit.prevent>
        <el-form-item label="用户名" prop="username">
          <el-input
            v-model="createForm.username"
            :maxlength="USERNAME_MAX_LENGTH"
            placeholder="字母开头，可含字母、数字、_ . -"
          />
        </el-form-item>
        <el-form-item label="显示名" prop="displayName">
          <el-input v-model="createForm.displayName" placeholder="请输入显示名" />
        </el-form-item>
        <el-form-item label="初始密码" prop="password">
          <el-input
            v-model="createForm.password"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="8–64 位，需同时包含字母与数字"
          />
        </el-form-item>
        <el-form-item label="角色" prop="roleId">
          <el-select v-model="createForm.roleId" placeholder="请选择角色" style="width: 100%">
            <el-option v-for="role in roles" :key="role.id" :label="role.name" :value="role.id">
              <span>{{ role.name }}</span>
              <el-tag v-if="role.isAdmin" size="small" type="danger" effect="plain" class="option-tag">
                管理员
              </el-tag>
              <el-tag v-if="role.isDefault" size="small" type="info" effect="plain" class="option-tag">
                默认
              </el-tag>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <!-- 编辑显示名 -->
    <el-dialog v-model="editVisible" title="编辑显示名" width="460px" :close-on-click-modal="false">
      <el-form ref="editFormRef" :model="editForm" :rules="editRules" label-width="88px" @submit.prevent>
        <el-form-item label="用户名">
          <span>{{ editForm.username }}</span>
        </el-form-item>
        <el-form-item label="显示名" prop="displayName">
          <el-input v-model="editForm.displayName" placeholder="请输入显示名" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editing" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 改绑角色 -->
    <el-dialog v-model="roleVisible" title="改绑角色" width="460px" :close-on-click-modal="false">
      <el-form ref="roleFormRef" :model="roleForm" :rules="roleRules" label-width="88px" @submit.prevent>
        <el-form-item label="用户名">
          <span>{{ roleForm.username }}</span>
        </el-form-item>
        <el-form-item label="角色" prop="roleId">
          <el-select v-model="roleForm.roleId" placeholder="请选择角色" style="width: 100%">
            <el-option v-for="role in roles" :key="role.id" :label="role.name" :value="role.id">
              <span>{{ role.name }}</span>
              <el-tag v-if="role.isAdmin" size="small" type="danger" effect="plain" class="option-tag">
                管理员
              </el-tag>
              <el-tag v-if="role.isDefault" size="small" type="info" effect="plain" class="option-tag">
                默认
              </el-tag>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <p class="text-muted">改绑后该账号的接口权限立即按新角色生效。</p>
      <template #footer>
        <el-button @click="roleVisible = false">取消</el-button>
        <el-button type="primary" :loading="binding" @click="submitBindRole">保存</el-button>
      </template>
    </el-dialog>

    <!-- 重置密码 -->
    <el-dialog
      v-model="resetVisible"
      title="重置密码"
      width="480px"
      :close-on-click-modal="false"
      @closed="clearResetPasswords"
    >
      <el-form ref="resetFormRef" :model="resetForm" :rules="resetRules" label-width="96px" @submit.prevent>
        <el-form-item label="用户名">
          <span>{{ resetForm.username }}</span>
        </el-form-item>
        <el-form-item label="新密码" prop="password">
          <el-input
            v-model="resetForm.password"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="8–64 位，需同时包含字母与数字"
          />
        </el-form-item>
        <el-form-item label="确认新密码" prop="confirmPassword">
          <el-input
            v-model="resetForm.confirmPassword"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="请再次输入新密码"
          />
        </el-form-item>
      </el-form>
      <p class="text-muted">重置后该账号的登录态会失效、锁定与失败计数会被清除，TOTP 绑定保持不变。</p>
      <template #footer>
        <el-button @click="resetVisible = false">取消</el-button>
        <el-button type="primary" :loading="resetting" @click="submitResetPassword">确认重置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.cell-tag {
  margin-left: 6px;
}

.option-tag {
  margin-left: 6px;
}

.text-muted {
  margin: 0;
}
</style>
