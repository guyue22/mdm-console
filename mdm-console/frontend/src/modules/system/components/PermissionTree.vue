<script setup lang="ts">
/**
 * 角色权限勾选树（见 001 spec §9.5、AC-62）。
 * 数据来自 GET /api/permissions 的分组（模块 → 接口），支持「模块全选」与「全选/清空」。
 * 对外只通过 v-model（string[] 权限键）交互，勾选结果按权限目录顺序输出。
 */
import { computed } from "vue"

import type { PermissionGroup } from "@/shared/types"

const props = defineProps<{
  groups: PermissionGroup[]
  modelValue: string[]
}>()

const emit = defineEmits<{
  (e: "update:modelValue", value: string[]): void
}>()

/** 权限目录中的全部权限键（按后端返回顺序） */
const allKeys = computed(() => props.groups.flatMap((group) => group.interfaces.map((item) => item.key)))

function moduleKeys(group: PermissionGroup): string[] {
  return group.interfaces.map((item) => item.key)
}

function selectedInModule(group: PermissionGroup): string[] {
  const keys = new Set(moduleKeys(group))
  return props.modelValue.filter((key) => keys.has(key))
}

function isModuleChecked(group: PermissionGroup): boolean {
  const keys = moduleKeys(group)
  return keys.length > 0 && selectedInModule(group).length === keys.length
}

function isModuleIndeterminate(group: PermissionGroup): boolean {
  const selected = selectedInModule(group).length
  const total = moduleKeys(group).length
  return selected > 0 && selected < total
}

function emitSelection(next: Set<string>): void {
  emit(
    "update:modelValue",
    allKeys.value.filter((key) => next.has(key)),
  )
}

/** 模板里 el-checkbox 的 update:model-value 回调参数为 CheckboxValueType，这里收窄后再用 */
function handleHeaderChange(group: PermissionGroup, checked: unknown): void {
  toggleModule(group, checked === true)
}

/** 模板里 el-checkbox-group 的 update:model-value 回调入参收窄 */
function handleGroupValueChange(group: PermissionGroup, values: unknown[]): void {
  onGroupChange(group, values)
}

function toggleModule(group: PermissionGroup, checked: boolean): void {
  const keys = moduleKeys(group)
  const next = new Set(props.modelValue)
  for (const key of keys) {
    if (checked) {
      next.add(key)
    } else {
      next.delete(key)
    }
  }
  emitSelection(next)
}

function onGroupChange(group: PermissionGroup, values: unknown[]): void {
  const keys = moduleKeys(group)
  const keySet = new Set(keys)
  const next = new Set(props.modelValue.filter((key) => !keySet.has(key)))
  for (const value of values) {
    const key = String(value)
    if (keySet.has(key)) {
      next.add(key)
    }
  }
  emitSelection(next)
}

function selectAll(): void {
  emitSelection(new Set(allKeys.value))
}

function clearAll(): void {
  emitSelection(new Set<string>())
}

const totalCount = computed(() => allKeys.value.length)
</script>

<template>
  <div class="permission-tree">
    <div class="permission-tree__toolbar">
      <el-button size="small" @click="selectAll">全选</el-button>
      <el-button size="small" @click="clearAll">清空</el-button>
      <span class="text-muted">已选 {{ modelValue.length }} / {{ totalCount }} 项</span>
    </div>

    <div class="permission-tree__modules">
      <div v-for="group in groups" :key="group.module" class="permission-tree__module">
        <div class="permission-tree__header">
          <el-checkbox
            :model-value="isModuleChecked(group)"
            :indeterminate="isModuleIndeterminate(group)"
            @update:model-value="handleHeaderChange(group, $event)"
          >
            {{ group.module }}
          </el-checkbox>
          <span class="text-muted">
            {{ selectedInModule(group).length }} / {{ group.interfaces.length }}
          </span>
        </div>

        <el-checkbox-group
          class="permission-tree__items"
          :model-value="selectedInModule(group)"
          @update:model-value="handleGroupValueChange(group, $event)"
        >
          <el-checkbox
            v-for="item in group.interfaces"
            :key="item.key"
            :value="item.key"
            class="permission-tree__item"
          >
            <span class="permission-tree__method">{{ item.method }}</span>
            <span class="permission-tree__path">{{ item.path }}</span>
            <span class="permission-tree__desc">{{ item.description }}</span>
          </el-checkbox>
        </el-checkbox-group>
      </div>
    </div>
  </div>
</template>

<style scoped>
.permission-tree__toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.permission-tree__modules {
  max-height: 360px;
  overflow-y: auto;
  padding: 4px 12px 4px 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.permission-tree__module {
  padding: 8px 0 4px 12px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.permission-tree__module:last-child {
  border-bottom: none;
}

.permission-tree__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.permission-tree__items {
  display: flex;
  flex-direction: column;
  padding-left: 20px;
}

.permission-tree__item {
  height: 26px;
  margin-right: 0;
}

.permission-tree__method {
  display: inline-block;
  min-width: 56px;
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 12px;
  color: var(--el-color-primary);
}

.permission-tree__path {
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 12px;
  color: var(--el-text-color-primary);
}

.permission-tree__desc {
  margin-left: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
