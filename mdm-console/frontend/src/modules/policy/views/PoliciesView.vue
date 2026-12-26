<script setup lang="ts">
/**
 * 策略列表页（见 004 spec §6.3、AC-46~AC-48、AC-52）。
 * 筛选：keyword + 状态（DRAFT/ACTIVE/DISABLED）+ 分页；
 * 列：名称、优先级、状态 tag、版本 vN、字段数、分配数、更新时间；
 * 行操作：编辑（先拉详情回显 body 与 fieldWarnings）、分配、版本、启用/停用（二次确认）、删除（二次确认）；
 * 所有操作后的刷新都保留当前筛选与页码。
 */
import { ElMessage, ElMessageBox } from "element-plus"
import { computed, onMounted, ref, watch } from "vue"

import PolicyAssignDialog from "@/modules/policy/components/PolicyAssignDialog.vue"
import PolicyEditDialog from "@/modules/policy/components/PolicyEditDialog.vue"
import PolicyVersionsDrawer from "@/modules/policy/components/PolicyVersionsDrawer.vue"
import {
  deletePolicy,
  disablePolicy,
  enablePolicy,
  getPolicy,
  listPolicies,
} from "@/modules/policy/api/policies"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { PolicyDetail, PolicyListItem, PolicyStatus } from "@/shared/types"
import { useAuthStore } from "@/stores/auth"

type TagType = "success" | "warning" | "info"

interface PolicyRef {
  id: number
  name: string
}

const STATUS_LABELS: Record<PolicyStatus, string> = {
  DRAFT: "草稿",
  ACTIVE: "已启用",
  DISABLED: "已停用",
}

const STATUS_TAG_TYPES: Record<PolicyStatus, TagType> = {
  DRAFT: "info",
  ACTIVE: "success",
  DISABLED: "warning",
}

const DEFAULT_PAGE_SIZE = 20
const PAGE_SIZES = [10, 20, 50, 100]
/** 创建策略的接口权限键（行操作权限键含路径参数，不做前端可见性裁剪） */
const PERM_CREATE_POLICY = "POST /api/policies"

const auth = useAuthStore()

const keyword = ref("")
const status = ref<PolicyStatus | undefined>(undefined)
const page = ref(1)
const size = ref(DEFAULT_PAGE_SIZE)
const total = ref(0)
const loading = ref(false)
const rows = ref<PolicyListItem[]>([])
const busyId = ref<number | null>(null)
const detailLoadingId = ref<number | null>(null)

const editVisible = ref(false)
const editingPolicy = ref<PolicyDetail | null>(null)
const assignVisible = ref(false)
const assigningPolicy = ref<PolicyRef | null>(null)
const versionsVisible = ref(false)
const versionsPolicy = ref<PolicyRef | null>(null)

const canCreate = computed(() => auth.hasPerm(PERM_CREATE_POLICY))

function asPolicy(row: unknown): PolicyListItem {
  return row as PolicyListItem
}

async function loadPolicies(): Promise<void> {
  loading.value = true
  try {
    const result = await listPolicies({
      page: page.value,
      size: size.value,
      keyword: keyword.value.trim() || undefined,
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

watch([page, size], () => {
  void loadPolicies()
})

onMounted(() => {
  void loadPolicies()
})

function handleSearch(): void {
  if (page.value === 1) {
    void loadPolicies()
    return
  }
  page.value = 1
}

function handleReset(): void {
  keyword.value = ""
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

/** 新建：policy 传 null，对话框进入新建模式并按字段目录动态渲染 */
function handleCreate(): void {
  editingPolicy.value = null
  editVisible.value = true
}

/** 编辑需先拉详情（PolicyDetail 才带 body 与 fieldWarnings） */
async function handleEdit(row: PolicyListItem): Promise<void> {
  if (detailLoadingId.value !== null) {
    return
  }
  detailLoadingId.value = row.id
  try {
    editingPolicy.value = await getPolicy(row.id)
    editVisible.value = true
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    detailLoadingId.value = null
  }
}

function handleAssign(row: PolicyListItem): void {
  assigningPolicy.value = { id: row.id, name: row.name }
  assignVisible.value = true
}

function handleVersions(row: PolicyListItem): void {
  versionsPolicy.value = { id: row.id, name: row.name }
  versionsVisible.value = true
}

async function runAction(
  row: PolicyListItem,
  action: () => Promise<unknown>,
  successMessage: string,
): Promise<void> {
  busyId.value = row.id
  try {
    await action()
    ElMessage.success(successMessage)
    await loadPolicies()
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}

async function handleEnable(row: PolicyListItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认启用策略「${row.name}」？启用后将参与冲突检测与后续下发。`,
      "启用策略",
    ))
  ) {
    return
  }
  await runAction(row, () => enablePolicy(row.id), "策略已启用")
}

async function handleDisable(row: PolicyListItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认停用策略「${row.name}」？停用后不再参与冲突检测，分配关系保留。`,
      "停用策略",
    ))
  ) {
    return
  }
  await runAction(row, () => disablePolicy(row.id), "策略已停用")
}

async function handleDelete(row: PolicyListItem): Promise<void> {
  if (
    !(await confirmAction(
      `确认删除策略「${row.name}」？将同时删除其版本快照与全部分配，且不可恢复。`,
      "删除策略",
    ))
  ) {
    return
  }
  busyId.value = row.id
  try {
    await deletePolicy(row.id)
    ElMessage.success("策略已删除")
    // 当前页删空且不是第一页时回到上一页（page 变化会触发 watch 重新加载）
    if (rows.value.length === 1 && page.value > 1) {
      page.value -= 1
    } else {
      await loadPolicies()
    }
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    busyId.value = null
  }
}
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <el-input
          v-model="keyword"
          placeholder="策略名称 / 说明"
          clearable
          class="policies__keyword"
          @keyup.enter="handleSearch"
        />
        <el-select
          v-model="status"
          clearable
          placeholder="全部状态"
          class="policies__filter"
          @change="handleSearch"
        >
          <el-option label="草稿" value="DRAFT" />
          <el-option label="已启用" value="ACTIVE" />
          <el-option label="已停用" value="DISABLED" />
        </el-select>
        <el-button type="primary" @click="handleSearch">搜索</el-button>
        <el-button @click="handleReset">重置</el-button>
      </div>
      <el-button v-if="canCreate" type="primary" @click="handleCreate">新建策略</el-button>
    </div>

    <el-card class="page__card" shadow="never">
      <el-table :data="rows" v-loading="loading" border stripe>
        <el-table-column label="名称" min-width="180" show-overflow-tooltip>
          <template #default="scope">
            <span class="policies__name">{{ asPolicy(scope.row).name }}</span>
            <div v-if="asPolicy(scope.row).description" class="text-muted">
              {{ asPolicy(scope.row).description }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="优先级" width="90" align="center">
          <template #default="scope">
            <el-tag size="small" type="warning" effect="plain">
              {{ asPolicy(scope.row).priority }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="scope">
            <el-tag :type="STATUS_TAG_TYPES[asPolicy(scope.row).status]" size="small">
              {{ STATUS_LABELS[asPolicy(scope.row).status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="版本" width="80" align="center">
          <template #default="scope">v{{ asPolicy(scope.row).version }}</template>
        </el-table-column>
        <el-table-column label="控制项" width="90" align="center">
          <template #default="scope">{{ asPolicy(scope.row).fieldCount }} 项</template>
        </el-table-column>
        <el-table-column label="分配数" width="90" align="center">
          <template #default="scope">{{ asPolicy(scope.row).assignmentCount }}</template>
        </el-table-column>
        <el-table-column label="更新时间" width="170">
          <template #default="scope">{{ formatDateTime(asPolicy(scope.row).updatedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="320" fixed="right">
          <template #default="scope">
            <el-button
              type="primary"
              link
              :loading="detailLoadingId === asPolicy(scope.row).id"
              @click="handleEdit(asPolicy(scope.row))"
            >
              编辑
            </el-button>
            <el-button type="primary" link @click="handleAssign(asPolicy(scope.row))">
              分配
            </el-button>
            <el-button type="primary" link @click="handleVersions(asPolicy(scope.row))">
              版本
            </el-button>
            <el-button
              v-if="asPolicy(scope.row).status !== 'ACTIVE'"
              type="success"
              link
              :loading="busyId === asPolicy(scope.row).id"
              @click="handleEnable(asPolicy(scope.row))"
            >
              启用
            </el-button>
            <el-button
              v-else
              type="warning"
              link
              :loading="busyId === asPolicy(scope.row).id"
              @click="handleDisable(asPolicy(scope.row))"
            >
              停用
            </el-button>
            <el-button
              type="danger"
              link
              :loading="busyId === asPolicy(scope.row).id"
              @click="handleDelete(asPolicy(scope.row))"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <span class="text-muted">暂无策略，点击右上角「新建策略」开始。</span>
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

    <PolicyEditDialog
      v-model="editVisible"
      :policy="editingPolicy"
      :field-warnings="editingPolicy?.fieldWarnings ?? []"
      @saved="loadPolicies"
    />
    <PolicyAssignDialog
      v-if="assigningPolicy"
      v-model="assignVisible"
      :policy-id="assigningPolicy.id"
      :policy-name="assigningPolicy.name"
      @changed="loadPolicies"
    />
    <PolicyVersionsDrawer
      v-if="versionsPolicy"
      v-model="versionsVisible"
      :policy-id="versionsPolicy.id"
      :policy-name="versionsPolicy.name"
    />
  </div>
</template>

<style scoped>
.policies__keyword {
  width: 280px;
}

.policies__filter {
  width: 150px;
}

.policies__name {
  font-weight: 600;
}
</style>
