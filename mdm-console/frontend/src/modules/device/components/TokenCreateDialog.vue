<script setup lang="ts">
/**
 * 创建注册令牌弹窗（见 002 spec AC-01、AC-03、AC-45）。
 * 成功后明文 token 仅存于本组件本地 ref，模态展示一次；关闭即清空，不写 store/storage/console/URL。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { reactive, ref, watch } from "vue"

import { createEnrollmentToken } from "@/modules/device/api/tokens"
import { toErrorMessage } from "@/shared/http"
import type { DeviceGroupItem } from "@/shared/types"

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ groups: DeviceGroupItem[] }>()
const emit = defineEmits<{ (e: "created"): void }>()

const formRef = ref<FormInstance>()
const submitting = ref(false)
/** 一次性明文注册令牌，仅本组件本地持有 */
const createdToken = ref("")
const form = reactive({
  name: "",
  expiresInMinutes: 60,
  maxUses: 1,
  groupIds: [] as number[],
})

const rules: FormRules = {
  name: [
    { required: true, message: "请输入令牌名称", trigger: "blur" },
    { min: 1, max: 64, message: "令牌名称需 1–64 个字符", trigger: "blur" },
  ],
}

function resetForm(): void {
  form.name = ""
  form.expiresInMinutes = 60
  form.maxUses = 1
  form.groupIds = []
  formRef.value?.clearValidate()
}

watch(visible, (next) => {
  if (next) {
    resetForm()
  }
})

function handleClosed(): void {
  createdToken.value = ""
  resetForm()
}

async function handleSubmit(): Promise<void> {
  if (!formRef.value || submitting.value) {
    return
  }
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) {
    return
  }
  submitting.value = true
  try {
    const result = await createEnrollmentToken({
      name: form.name.trim(),
      expiresInMinutes: form.expiresInMinutes,
      maxUses: form.maxUses,
      groupIds: form.groupIds.length > 0 ? form.groupIds : undefined,
    })
    createdToken.value = result.token
    form.name = ""
    form.groupIds = []
    emit("created")
    ElMessage.success("注册令牌已创建")
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    submitting.value = false
  }
}

async function copyToken(): Promise<void> {
  if (!createdToken.value) {
    return
  }
  try {
    await navigator.clipboard.writeText(createdToken.value)
    ElMessage.success("已复制到剪贴板")
  } catch {
    ElMessage.warning("复制失败，请手动选中复制")
  }
}

function handleClose(): void {
  createdToken.value = ""
  visible.value = false
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="createdToken ? '注册令牌已创建' : '创建注册令牌'"
    width="520px"
    :close-on-click-modal="false"
    append-to-body
    @closed="handleClosed"
  >
    <div v-if="createdToken" class="token-result">
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="明文令牌仅显示一次，关闭后无法再次查看，请妥善保存。"
      />
      <div class="token-result__label">注册令牌</div>
      <el-input :model-value="createdToken" readonly>
        <template #append>
          <el-button @click="copyToken">复制</el-button>
        </template>
      </el-input>
      <p class="text-muted">该令牌可用于设备端注册；达到最大次数、过期或吊销后立即失效。</p>
    </div>
    <el-form v-else ref="formRef" :model="form" :rules="rules" label-width="116px" @submit.prevent>
      <el-form-item label="令牌名称" prop="name">
        <el-input v-model="form.name" maxlength="64" placeholder="请输入令牌名称（1–64 字符）" />
      </el-form-item>
      <el-form-item label="有效期（分钟）" prop="expiresInMinutes">
        <el-input-number
          v-model="form.expiresInMinutes"
          :min="1"
          :max="10080"
          :step="1"
          :step-strictly="true"
          controls-position="right"
          class="token-form__number"
        />
        <span class="text-muted token-form__hint">1–10080 分钟（≤7 天）</span>
      </el-form-item>
      <el-form-item label="最大使用次数" prop="maxUses">
        <el-input-number
          v-model="form.maxUses"
          :min="1"
          :max="100"
          :step="1"
          :step-strictly="true"
          controls-position="right"
          class="token-form__number"
        />
        <span class="text-muted token-form__hint">1–100 次，默认 1（一次性）</span>
      </el-form-item>
      <el-form-item label="预绑分组" prop="groupIds">
        <el-select
          v-model="form.groupIds"
          multiple
          filterable
          clearable
          placeholder="可选，注册成功后自动加入分组"
          class="token-form__select"
        >
          <el-option v-for="group in props.groups" :key="group.id" :label="group.name" :value="group.id" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <template v-if="createdToken">
        <el-button type="primary" @click="handleClose">我已保存，关闭</el-button>
      </template>
      <template v-else>
        <el-button :disabled="submitting" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">创建</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<style scoped>
.token-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.token-result__label {
  font-size: 13px;
  font-weight: 600;
}

.token-form__number {
  width: 180px;
}

.token-form__select {
  width: 100%;
}

.token-form__hint {
  margin-left: 8px;
}
</style>
