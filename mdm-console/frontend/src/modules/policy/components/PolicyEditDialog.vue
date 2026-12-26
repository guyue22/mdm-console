<script setup lang="ts">
/**
 * 新建 / 编辑策略对话框（见 004 spec §6.3、AC-48、AC-52）。
 * 字段区完全由 GET /api/policy-fields 动态渲染（不硬编码字段清单）：
 *   bool → 「启用该字段」勾选 + el-switch（未勾选启用 → 不进 body；启用后可取 true/false）
 *   int  → el-input-number（带 constraints.min/max 与范围提示；留空 → 不进 body）
 * 提交前校验：至少 1 个已设置字段；后端 1001/1005/1006 文案经 toErrorMessage 原样展示。
 * 编辑时回显已有 body（已存在字段启用并赋值）与 fieldWarnings 提示条（不阻断保存）。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { computed, reactive, ref, watch } from "vue"

import { createPolicy, getPolicyFields, updatePolicy } from "@/modules/policy/api/policies"
import { toErrorMessage } from "@/shared/http"
import type {
  PolicyBody,
  PolicyCreatePayload,
  PolicyDetail,
  PolicyFieldMeta,
  PolicyFieldValue,
  PolicyFieldWarning,
  PolicyUpdatePayload,
} from "@/shared/types"

/** 单个字段的表单状态：bool 用 enabled + boolValue；int 用 intValue（null = 未设置） */
interface FieldState {
  enabled: boolean
  boolValue: boolean
  intValue: number | null
}

interface FieldRow {
  meta: PolicyFieldMeta
  state: FieldState
}

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{
  /** null 表示新建；非 null 表示编辑该策略 */
  policy: PolicyDetail | null
  fieldWarnings?: PolicyFieldWarning[]
}>()
const emit = defineEmits<{ (e: "saved"): void }>()

const formRef = ref<FormInstance>()
const loadingFields = ref(false)
const submitting = ref(false)
const fieldRows = ref<FieldRow[]>([])
const form = reactive({
  name: "",
  description: "",
  priority: 50,
})

const rules: FormRules = {
  name: [
    { required: true, message: "请输入策略名称", trigger: "blur" },
    { min: 1, max: 64, message: "策略名称需 1–64 个字符", trigger: "blur" },
  ],
}

const isEdit = computed(() => props.policy !== null)
const warnings = computed<PolicyFieldWarning[]>(() => props.fieldWarnings ?? [])
const labelMap = computed(() => new Map(fieldRows.value.map((row) => [row.meta.key, row.meta.label])))

function fieldLabel(key: string): string {
  return labelMap.value.get(key) ?? key
}

function fieldRangeText(meta: PolicyFieldMeta): string {
  const min = meta.constraints?.min
  const max = meta.constraints?.max
  const unit = meta.constraints?.unit ?? ""
  if (typeof min === "number" && typeof max === "number") {
    return `范围 ${min}–${max}${unit}`
  }
  if (typeof min === "number") {
    return `≥ ${min}${unit}`
  }
  if (typeof max === "number") {
    return `≤ ${max}${unit}`
  }
  return unit
}

/** 由既有 body 生成字段初值（编辑回显 / 新建全未设置） */
function buildState(meta: PolicyFieldMeta, body: PolicyBody | null): FieldState {
  const raw: PolicyFieldValue | undefined = body ? body[meta.key] : undefined
  if (meta.type === "bool") {
    return {
      enabled: typeof raw === "boolean",
      boolValue: typeof raw === "boolean" ? raw : true,
      intValue: null,
    }
  }
  return {
    enabled: false,
    boolValue: false,
    intValue: typeof raw === "number" && Number.isFinite(raw) ? raw : null,
  }
}

function resetForm(): void {
  form.name = props.policy?.name ?? ""
  form.description = props.policy?.description ?? ""
  form.priority = props.policy?.priority ?? 50
  formRef.value?.clearValidate()
}

async function init(): Promise<void> {
  resetForm()
  loadingFields.value = true
  try {
    const result = await getPolicyFields()
    const body = props.policy?.body ?? null
    fieldRows.value = result.items.map((meta) => ({ meta, state: buildState(meta, body) }))
  } catch (error) {
    fieldRows.value = []
    ElMessage.error(toErrorMessage(error))
  } finally {
    loadingFields.value = false
  }
}

watch(visible, (next) => {
  if (next) {
    void init()
  }
})

/** 只收集「已设置」的字段：bool 需勾选启用；int 需为有限数字 */
function buildBody(): PolicyBody {
  const body: PolicyBody = {}
  for (const row of fieldRows.value) {
    if (row.meta.type === "bool") {
      if (row.state.enabled) {
        body[row.meta.key] = row.state.boolValue
      }
      continue
    }
    const value = row.state.intValue
    if (typeof value === "number" && Number.isFinite(value)) {
      body[row.meta.key] = value
    }
  }
  return body
}

function clearIntValue(row: FieldRow): void {
  row.state.intValue = null
}

async function handleSubmit(): Promise<void> {
  if (!formRef.value || submitting.value) {
    return
  }
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  const body = buildBody()
  if (Object.keys(body).length === 0) {
    ElMessage.warning("请至少设置一个控制项（布尔字段需勾选「启用该字段」，整数字段需填写取值）")
    return
  }
  const trimmedName = form.name.trim()
  const trimmedDescription = form.description.trim()
  const payload: PolicyCreatePayload = {
    name: trimmedName,
    description: trimmedDescription ? trimmedDescription : null,
    priority: form.priority,
    body,
  }
  submitting.value = true
  try {
    if (props.policy) {
      const updatePayload: PolicyUpdatePayload = { ...payload }
      await updatePolicy(props.policy.id, updatePayload)
      ElMessage.success("策略已更新")
    } else {
      await createPolicy(payload)
      ElMessage.success("策略已创建")
    }
    emit("saved")
    visible.value = false
  } catch (error) {
    // 后端 1001（校验）/ 1005（重名）/ 1006（状态）文案原样展示
    ElMessage.error(toErrorMessage(error))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="isEdit ? `编辑策略 · ${props.policy?.name ?? ''}` : '新建策略'"
    width="760px"
    :close-on-click-modal="false"
    append-to-body
  >
    <div v-loading="loadingFields" class="policy-edit">
      <el-alert
        v-if="warnings.length > 0"
        type="warning"
        :closable="false"
        show-icon
        title="字段兼容提示（不阻断保存与启用）"
      >
        <ul class="policy-edit__warnings">
          <li v-for="warning in warnings" :key="warning.field">
            字段「{{ fieldLabel(warning.field) }}」需 API ≥ {{ warning.minApiLevel }}，影响
            {{ warning.affectedDeviceCount }} 台设备
          </li>
        </ul>
      </el-alert>

      <el-form ref="formRef" :model="form" :rules="rules" label-width="92px" @submit.prevent>
        <el-form-item label="策略名称" prop="name">
          <el-input v-model="form.name" maxlength="64" show-word-limit placeholder="1–64 个字符" />
        </el-form-item>
        <el-form-item label="说明" prop="description">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="可选，策略用途说明（≤200 字符）"
          />
        </el-form-item>
        <el-form-item label="优先级" prop="priority">
          <el-input-number
            v-model="form.priority"
            :min="1"
            :max="100"
            :step="1"
            :step-strictly="true"
            controls-position="right"
            class="policy-edit__number"
          />
          <span class="text-muted policy-edit__hint">1–100，数值越大越优先</span>
        </el-form-item>
        <el-form-item label="控制项" prop="body">
          <div class="policy-edit__fields">
            <p class="text-muted">
              只提交已设置的控制项：布尔字段需勾选「启用该字段」；整数字段留空则不写入策略体。
            </p>
            <div v-for="row in fieldRows" :key="row.meta.key" class="field-row">
              <div class="field-row__info">
                <span class="field-row__label">{{ row.meta.label }}</span>
                <code class="field-row__key">{{ row.meta.key }}</code>
                <el-tag size="small" type="info" effect="plain">API ≥ {{ row.meta.minApiLevel }}</el-tag>
              </div>
              <div v-if="row.meta.type === 'bool'" class="field-row__control">
                <el-checkbox v-model="row.state.enabled">启用该字段</el-checkbox>
                <el-switch
                  v-model="row.state.boolValue"
                  :disabled="!row.state.enabled"
                  active-text="true"
                  inactive-text="false"
                />
                <span v-if="!row.state.enabled" class="text-muted">未启用（不写入策略体）</span>
              </div>
              <div v-else class="field-row__control">
                <el-input-number
                  v-model="row.state.intValue"
                  :min="row.meta.constraints?.min"
                  :max="row.meta.constraints?.max"
                  :step="1"
                  :step-strictly="true"
                  controls-position="right"
                  placeholder="未设置"
                  class="field-row__number"
                />
                <span v-if="fieldRangeText(row.meta)" class="text-muted">{{ fieldRangeText(row.meta) }}</span>
                <el-button
                  v-if="row.state.intValue !== null"
                  link
                  type="info"
                  size="small"
                  @click="clearIntValue(row)"
                >
                  清除
                </el-button>
                <span v-else class="text-muted">未填写（不写入策略体）</span>
              </div>
            </div>
            <el-empty
              v-if="!loadingFields && fieldRows.length === 0"
              description="字段目录加载失败，请关闭后重试"
              :image-size="60"
            />
          </div>
        </el-form-item>
      </el-form>
    </div>
    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="submitting"
        :disabled="loadingFields"
        @click="handleSubmit"
      >
        {{ isEdit ? "保存" : "创建" }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.policy-edit {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.policy-edit__warnings {
  margin: 4px 0 0;
  padding-left: 18px;
  line-height: 1.6;
}

.policy-edit__number {
  width: 160px;
}

.policy-edit__hint {
  margin-left: 8px;
}

.policy-edit__fields {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.field-row {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-row__info {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.field-row__label {
  font-size: 13px;
  font-weight: 600;
}

.field-row__key {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background-color: var(--el-fill-color-light);
  padding: 1px 6px;
  border-radius: 3px;
}

.field-row__control {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.field-row__number {
  width: 150px;
}
</style>
