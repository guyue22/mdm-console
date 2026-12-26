<script setup lang="ts">
/**
 * 编辑设备归属/资产与基础字段弹窗（见 002 spec AC-23、AC-47）。
 * 仅提交 PATCH /api/devices/{id} 白名单字段，不含设备令牌/哈希。
 */
import { ElMessage } from "element-plus"
import { reactive, ref, watch } from "vue"

import { updateDevice } from "@/modules/device/api/devices"
import { toErrorMessage } from "@/shared/http"
import type { DeviceItem, UpdateDevicePayload } from "@/shared/types"

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ device: DeviceItem | null }>()
const emit = defineEmits<{ (e: "saved"): void }>()

const submitting = ref(false)
const form = reactive({
  serial: "",
  brand: "",
  model: "",
  department: "",
  owner: "",
  location: "",
  assetNo: "",
})

function fillForm(): void {
  const device = props.device
  form.serial = device?.serial ?? ""
  form.brand = device?.brand ?? ""
  form.model = device?.model ?? ""
  form.department = device?.department ?? ""
  form.owner = device?.owner ?? ""
  form.location = device?.location ?? ""
  form.assetNo = device?.assetNo ?? ""
}

watch(
  () => [visible.value, props.device] as const,
  ([next]) => {
    if (next) {
      fillForm()
    }
  },
  { immediate: true },
)

async function handleSubmit(): Promise<void> {
  if (!props.device || submitting.value) {
    return
  }
  const optional = (value: string): string | null => {
    const trimmed = value.trim()
    return trimmed ? trimmed : null
  }
  const payload: UpdateDevicePayload = {
    serial: optional(form.serial),
    brand: optional(form.brand),
    model: optional(form.model),
    department: optional(form.department),
    owner: optional(form.owner),
    location: optional(form.location),
    assetNo: optional(form.assetNo),
  }
  submitting.value = true
  try {
    await updateDevice(props.device.id, payload)
    ElMessage.success("设备信息已更新")
    emit("saved")
    visible.value = false
  } catch (error) {
    ElMessage.error(toErrorMessage(error))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="编辑设备归属"
    width="520px"
    :close-on-click-modal="false"
    append-to-body
  >
    <el-form label-width="96px" @submit.prevent>
      <el-form-item label="设备标识">
        <span class="text-muted">{{ props.device?.deviceId ?? "—" }}</span>
      </el-form-item>
      <el-form-item label="序列号">
        <el-input v-model="form.serial" maxlength="128" placeholder="可选，序列号" />
      </el-form-item>
      <el-form-item label="品牌">
        <el-input v-model="form.brand" maxlength="64" placeholder="可选，品牌" />
      </el-form-item>
      <el-form-item label="型号">
        <el-input v-model="form.model" maxlength="64" placeholder="可选，型号" />
      </el-form-item>
      <el-form-item label="归属部门">
        <el-input v-model="form.department" maxlength="64" placeholder="可选，归属部门" />
      </el-form-item>
      <el-form-item label="责任人">
        <el-input v-model="form.owner" maxlength="64" placeholder="可选，责任人" />
      </el-form-item>
      <el-form-item label="位置">
        <el-input v-model="form.location" maxlength="128" placeholder="可选，位置" />
      </el-form-item>
      <el-form-item label="资产编号">
        <el-input v-model="form.assetNo" maxlength="64" placeholder="可选，资产编号" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>
