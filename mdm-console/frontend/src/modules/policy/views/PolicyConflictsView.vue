<script setup lang="ts">
/**
 * 冲突检测页（见 004 spec §6.3、AC-51）。
 * 默认列出全部冲突；策略下拉过滤（选择某策略 → 传 policyId，0 = 全部策略不传参）。
 * 每项展示字段中文标签 + key、涉及策略与取值（优先级 tag、preferredPolicyId 标「建议按此裁定」）、
 * 受影响设备数与前若干 deviceId（devicesTruncated 时提示「等 N 台」）；无冲突显示空态。
 * 冲突为读时实时计算，页面不轮询、不做本地缓存。
 */
import { ElMessage } from "element-plus"
import { computed, onMounted, ref } from "vue"

import { listPolicyConflicts } from "@/modules/policy/api/conflicts"
import { getPolicyFields, listPolicies } from "@/modules/policy/api/policies"
import { toErrorMessage } from "@/shared/http"
import type {
  ConflictItem,
  ConflictValue,
  PolicyFieldMeta,
  PolicyFieldValue,
  PolicyListItem,
} from "@/shared/types"

/** 「全部策略」哨兵值（策略主键自增，0 不会与真实策略冲突；此时不向后端传 policyId） */
const ALL_POLICY_ID = 0
/** 每个冲突项最多展示的 deviceId 标签数（超出以「等 N 台」概括；后端最多返回 50 条） */
const DEVICE_TAG_LIMIT = 10

const loading = ref(false)
const errorMessage = ref("")
const policyId = ref<number>(ALL_POLICY_ID)
const policies = ref<PolicyListItem[]>([])
const fields = ref<PolicyFieldMeta[]>([])
const items = ref<ConflictItem[]>([])
const total = ref(0)

const fieldMap = computed(() => new Map(fields.value.map((field) => [field.key, field])))

function asConflictValue(row: unknown): ConflictValue {
  return row as ConflictValue
}

function fieldLabel(key: string): string {
  return fieldMap.value.get(key)?.label ?? key
}

function fieldApiHint(key: string): string {
  const minApiLevel = fieldMap.value.get(key)?.minApiLevel
  return typeof minApiLevel === "number" ? `API ≥ ${minApiLevel}` : ""
}

function formatValue(value: PolicyFieldValue): string {
  if (typeof value === "boolean") {
    return value ? "true" : "false"
  }
  return String(value)
}

function visibleDevices(item: ConflictItem): string[] {
  return item.affectedDevices.slice(0, DEVICE_TAG_LIMIT)
}

/** 受影响设备数超出标签展示数时给出「等 N 台」提示 */
function deviceOverflowText(item: ConflictItem): string {
  const shown = visibleDevices(item).length
  if (item.affectedDeviceCount <= shown) {
    return ""
  }
  const prefix = item.devicesTruncated ? "已截断，" : ""
  return `${prefix}等 ${item.affectedDeviceCount} 台`
}

async function loadConflicts(): Promise<void> {
  loading.value = true
  errorMessage.value = ""
  try {
    const params = policyId.value === ALL_POLICY_ID ? undefined : { policyId: policyId.value }
    const result = await listPolicyConflicts(params)
    items.value = result.items
    total.value = result.total
  } catch (error) {
    items.value = []
    total.value = 0
    errorMessage.value = toErrorMessage(error)
    ElMessage.error(errorMessage.value)
  } finally {
    loading.value = false
  }
}

/** 策略下拉与字段中文标签为辅助信息：加载失败不阻断冲突清单展示（标签降级为 key） */
async function loadPoliciesForFilter(): Promise<void> {
  try {
    const result = await listPolicies({ page: 1, size: 100 })
    policies.value = result.items
  } catch {
    policies.value = []
  }
}

async function loadFields(): Promise<void> {
  try {
    const result = await getPolicyFields()
    fields.value = result.items
  } catch {
    fields.value = []
  }
}

onMounted(() => {
  void Promise.all([loadConflicts(), loadPoliciesForFilter(), loadFields()])
})

function handleFilterChange(): void {
  void loadConflicts()
}

function handleRefresh(): void {
  void loadConflicts()
}
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <div class="page__toolbar-left">
        <el-select
          v-model="policyId"
          placeholder="全部策略"
          class="conflicts__filter"
          @change="handleFilterChange"
        >
          <el-option label="全部策略" :value="ALL_POLICY_ID" />
          <el-option
            v-for="policy in policies"
            :key="policy.id"
            :label="policy.name"
            :value="policy.id"
          />
        </el-select>
        <el-button type="primary" @click="handleRefresh">刷新</el-button>
      </div>
      <span class="text-muted">共 {{ total }} 项冲突</span>
    </div>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="仅已启用（ACTIVE）策略参与冲突检测；最终生效策略以下发（005）为准"
    />

    <el-alert v-if="errorMessage" type="error" :closable="false" show-icon :title="errorMessage" />

    <el-card class="page__card" shadow="never" v-loading="loading">
      <div v-if="items.length > 0" class="conflicts">
        <div v-for="item in items" :key="item.field" class="conflict">
          <div class="conflict__head">
            <span class="conflict__label">{{ fieldLabel(item.field) }}</span>
            <code class="conflict__key">{{ item.field }}</code>
            <el-tag v-if="fieldApiHint(item.field)" size="small" type="info" effect="plain">
              {{ fieldApiHint(item.field) }}
            </el-tag>
            <el-tag size="small" type="danger">受影响设备 {{ item.affectedDeviceCount }} 台</el-tag>
          </div>

          <el-table :data="item.values" size="small" border class="conflict__values">
            <el-table-column label="策略" min-width="180" show-overflow-tooltip>
              <template #default="scope">
                {{ asConflictValue(scope.row).policyName }}
              </template>
            </el-table-column>
            <el-table-column label="优先级" width="90" align="center">
              <template #default="scope">
                <el-tag size="small" type="warning" effect="plain">
                  {{ asConflictValue(scope.row).priority }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="取值" width="110" align="center">
              <template #default="scope">
                <code class="conflict__value">{{ formatValue(asConflictValue(scope.row).value) }}</code>
              </template>
            </el-table-column>
            <el-table-column label="裁定预览" width="140" align="center">
              <template #default="scope">
                <el-tag
                  v-if="asConflictValue(scope.row).policyId === item.preferredPolicyId"
                  size="small"
                  type="success"
                >
                  建议按此裁定
                </el-tag>
                <span v-else class="text-muted">—</span>
              </template>
            </el-table-column>
          </el-table>

          <div class="conflict__devices">
            <span class="text-muted">受影响设备：</span>
            <el-tag
              v-for="deviceId in visibleDevices(item)"
              :key="deviceId"
              size="small"
              effect="plain"
              class="conflict__device"
            >
              {{ deviceId }}
            </el-tag>
            <span v-if="deviceOverflowText(item)" class="text-muted">
              {{ deviceOverflowText(item) }}
            </span>
          </div>
        </div>
      </div>
      <el-empty v-else-if="!loading && !errorMessage" description="当前没有策略冲突" />
    </el-card>
  </div>
</template>

<style scoped>
.conflicts__filter {
  width: 220px;
}

.conflicts {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.conflict {
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.conflict__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.conflict__label {
  font-size: 14px;
  font-weight: 600;
}

.conflict__key {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background-color: var(--el-fill-color-light);
  padding: 1px 6px;
  border-radius: 3px;
}

.conflict__value {
  font-size: 13px;
  font-weight: 600;
}

.conflict__devices {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.conflict__device {
  font-family: Menlo, Consolas, monospace;
}
</style>
