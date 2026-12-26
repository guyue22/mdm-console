<script setup lang="ts">
/**
 * 策略版本历史抽屉（见 004 spec §6.3、AC-50）。
 * el-drawer + el-timeline 倒序展示 version / 时间 / 操作人 / 优先级 / 策略体 JSON（<pre> 只读）。
 * 每次打开重新拉取，新增版本后重新打开可见最新条目。
 */
import { ElMessage } from "element-plus"
import { computed, ref, watch } from "vue"

import { listPolicyVersions } from "@/modules/policy/api/policies"
import { formatDateTime } from "@/shared/format"
import { toErrorMessage } from "@/shared/http"
import type { PolicyBody, PolicyVersionItem } from "@/shared/types"

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ policyId: number; policyName: string }>()

const loading = ref(false)
const versions = ref<PolicyVersionItem[]>([])

/** 最高版本号（时间线最新条目标记为主色） */
const latestVersion = computed(() =>
  versions.value.reduce((max, item) => (item.version > max ? item.version : max), 0),
)

async function loadVersions(): Promise<void> {
  if (loading.value) {
    return
  }
  loading.value = true
  try {
    const result = await listPolicyVersions(props.policyId)
    // 后端已倒序返回；前端再按 version 降序稳定排序一次，不依赖响应顺序
    versions.value = [...result.items].sort((a, b) => b.version - a.version)
  } catch (error) {
    versions.value = []
    ElMessage.error(toErrorMessage(error))
  } finally {
    loading.value = false
  }
}

// immediate：父组件 v-if 挂载时 visible 已为 true，需在挂载即加载
watch(
  visible,
  (next) => {
    if (!next) {
      return
    }
    versions.value = []
    void loadVersions()
  },
  { immediate: true },
)

function formatBody(body: PolicyBody): string {
  return JSON.stringify(body, null, 2)
}
</script>

<template>
  <el-drawer
    v-model="visible"
    :title="`版本历史 · ${props.policyName}`"
    size="560px"
    direction="rtl"
    append-to-body
  >
    <div v-loading="loading" class="versions">
      <el-timeline v-if="versions.length > 0">
        <el-timeline-item
          v-for="item in versions"
          :key="item.version"
          :timestamp="formatDateTime(item.createdAt)"
          placement="top"
          :type="item.version === latestVersion ? 'primary' : 'info'"
          :hollow="item.version !== latestVersion"
        >
          <div class="versions__item">
            <div class="versions__head">
              <el-tag size="small" type="primary" effect="dark">v{{ item.version }}</el-tag>
              <span class="versions__name">{{ item.name }}</span>
              <el-tag size="small" type="warning" effect="plain">
                优先级 {{ item.priority }}
              </el-tag>
              <span class="text-muted">操作人：{{ item.createdByUsername }}</span>
            </div>
            <p v-if="item.description" class="versions__desc">{{ item.description }}</p>
            <pre class="versions__body">{{ formatBody(item.body) }}</pre>
          </div>
        </el-timeline-item>
      </el-timeline>
      <el-empty v-else-if="!loading" description="暂无版本记录" :image-size="60" />
    </div>
  </el-drawer>
</template>

<style scoped>
.versions {
  min-height: 120px;
}

.versions__item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.versions__head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.versions__name {
  font-size: 13px;
  font-weight: 600;
}

.versions__desc {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.versions__body {
  margin: 0;
  padding: 8px 10px;
  background-color: var(--el-fill-color-light);
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
  color: var(--el-text-color-regular);
}
</style>
