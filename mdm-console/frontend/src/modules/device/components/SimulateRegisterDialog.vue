<script setup lang="ts">
/**
 * 管理台模拟注册弹窗（见 002 spec AC-37~AC-39、AC-46）。
 * 与真实设备注册共用后端同一服务；成功后 deviceToken 仅在本组件本地 ref 展示一次，关闭即清空。
 */
import { ElMessage } from "element-plus"
import type { FormInstance, FormRules } from "element-plus"
import { reactive, ref, watch } from "vue"

import { simulateRegister } from "@/modules/device/api/tokens"
import { toErrorMessage } from "@/shared/http"
import type { ValidatorCallback } from "@/shared/validators"

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ tokenId: number; tokenName: string }>()
const emit = defineEmits<{ (e: "registered"): void; (e: "go-devices"): void }>()

const DEVICE_ID_PATTERN = /^[A-Za-z0-9._:-]{3,128}$/
const SPL_PATTERN = /^\d{4}-(0[1-9]|1[0-2])-(01|05)$/

const formRef = ref<FormInstance>()
const submitting = ref(false)
/** 一次性明文设备令牌，仅本组件本地持有 */
const createdDeviceToken = ref("")
const createdDeviceId = ref("")
const form = reactive({
  deviceId: "",
  brand: "",
  model: "",
  androidVersion: "",
  apiLevel: undefined as number | undefined,
  rom: "",
  securityPatchLevel: "",
})

function validateDeviceId(_rule: unknown, value: string, callback: ValidatorCallback): void {
  if (value && !DEVICE_ID_PATTERN.test(value)) {
    callback(new Error("设备标识需 3–128 位，仅允许字母、数字、._:-"))
    return
  }
  callback()
}

function validateApiLevel(_rule: unknown, value: number | undefined, callback: ValidatorCallback): void {
  if (value !== undefined && value !== null && (!Number.isInteger(value) || value < 20 || value > 40)) {
    callback(new Error("API 级别需为 20–40 的整数"))
    return
  }
  callback()
}

function validateSpl(_rule: unknown, value: string, callback: ValidatorCallback): void {
  if (value && !SPL_PATTERN.test(value)) {
    callback(new Error("安全补丁级别需为 YYYY-MM-DD，且日为 01 或 05"))
    return
  }
  callback()
}

const rules: FormRules = {
  deviceId: [{ validator: validateDeviceId, trigger: "blur" }],
  apiLevel: [{ validator: validateApiLevel, trigger: "blur" }],
  securityPatchLevel: [{ validator: validateSpl, trigger: "blur" }],
}

function resetForm(): void {
  form.deviceId = ""
  form.brand = ""
  form.model = ""
  form.androidVersion = ""
  form.apiLevel = undefined
  form.rom = ""
  form.securityPatchLevel = ""
  formRef.value?.clearValidate()
}

watch(visible, (next) => {
  if (next) {
    resetForm()
  }
})

function handleClosed(): void {
  createdDeviceToken.value = ""
  createdDeviceId.value = ""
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
    const result = await simulateRegister(props.tokenId, {
      deviceId: form.deviceId.trim() || undefined,
      brand: form.brand.trim() || undefined,
      model: form.model.trim() || undefined,
      androidVersion: form.androidVersion.trim() || undefined,
      apiLevel: form.apiLevel,
      rom: form.rom.trim() || undefined,
      securityPatchLevel: form.securityPatchLevel.trim() || undefined,
    })
    createdDeviceId.value = result.deviceId
    createdDeviceToken.value = result.deviceToken
    emit("registered")
    ElMessage.success("模拟注册成功")
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    submitting.value = false
  }
}

async function copyToken(): Promise<void> {
  if (!createdDeviceToken.value) {
    return
  }
  try {
    await navigator.clipboard.writeText(createdDeviceToken.value)
    ElMessage.success("已复制到剪贴板")
  } catch {
    ElMessage.warning("复制失败，请手动选中复制")
  }
}

function handleGoDevices(): void {
  createdDeviceToken.value = ""
  createdDeviceId.value = ""
  visible.value = false
  emit("go-devices")
}

function handleClose(): void {
  createdDeviceToken.value = ""
  createdDeviceId.value = ""
  visible.value = false
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="createdDeviceToken ? '模拟注册成功' : '模拟设备注册'"
    width="520px"
    :close-on-click-modal="false"
    append-to-body
    @closed="handleClosed"
  >
    <div v-if="createdDeviceToken" class="result">
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="设备令牌仅显示一次，关闭后无法再次查看，请妥善保存。"
      />
      <div class="result__label">设备标识</div>
      <div class="result__device-id">{{ createdDeviceId }}</div>
      <div class="result__label">设备令牌</div>
      <el-input :model-value="createdDeviceToken" readonly>
        <template #append>
          <el-button @click="copyToken">复制</el-button>
        </template>
      </el-input>
      <p class="text-muted">该设备令牌仅存哈希；可在设备列表查看并管理刚注册的设备。</p>
    </div>
    <el-form v-else ref="formRef" :model="form" :rules="rules" label-width="132px" @submit.prevent>
      <el-alert
        type="info"
        :closable="false"
        show-icon
        :title="`使用令牌「${props.tokenName}」模拟注册，将消耗一次使用次数并应用预绑分组。`"
        class="form__alert"
      />
      <el-form-item label="设备标识" prop="deviceId">
        <el-input v-model="form.deviceId" maxlength="128" placeholder="可选，留空自动生成 SIM-<12位十六进制>" />
      </el-form-item>
      <el-form-item label="品牌" prop="brand">
        <el-input v-model="form.brand" maxlength="64" placeholder="可选，如 Xiaomi" />
      </el-form-item>
      <el-form-item label="型号" prop="model">
        <el-input v-model="form.model" maxlength="64" placeholder="可选，如 Redmi Note 13" />
      </el-form-item>
      <el-form-item label="Android 版本" prop="androidVersion">
        <el-input v-model="form.androidVersion" maxlength="32" placeholder="可选，如 14" />
      </el-form-item>
      <el-form-item label="API 级别" prop="apiLevel">
        <el-input-number
          v-model="form.apiLevel"
          :min="20"
          :max="40"
          :step="1"
          :step-strictly="true"
          controls-position="right"
          placeholder="可选，20–40"
        />
      </el-form-item>
      <el-form-item label="ROM" prop="rom">
        <el-input v-model="form.rom" maxlength="64" placeholder="可选，如 HyperOS" />
      </el-form-item>
      <el-form-item label="安全补丁级别" prop="securityPatchLevel">
        <el-input v-model="form.securityPatchLevel" maxlength="10" placeholder="可选，如 2026-12-01 或 2026-12-05" />
      </el-form-item>
    </el-form>
    <template #footer>
      <template v-if="createdDeviceToken">
        <el-button @click="handleClose">关闭</el-button>
        <el-button type="primary" @click="handleGoDevices">前往设备列表</el-button>
      </template>
      <template v-else>
        <el-button :disabled="submitting" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">模拟注册</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<style scoped>
.result {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.result__label {
  font-size: 13px;
  font-weight: 600;
}

.result__device-id {
  font-family: monospace;
  font-size: 13px;
}

.form__alert {
  margin-bottom: 16px;
}
</style>
