/**
 * 展示层格式化工具（纯函数）。
 */

const EMPTY_TEXT = "—"
const TIMEZONE_PATTERN = /(?:[zZ]|[+-]\d{2}:?\d{2})$/

function pad2(value: number): string {
  return String(value).padStart(2, "0")
}

/**
 * 后端返回的 UTC ISO-8601 时间 → 本地时区 `YYYY-MM-DD HH:mm`；空值/非法值展示 `—`。
 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return EMPTY_TEXT
  }
  // 后端约定带 Z；若为不带时区的串则按 UTC 解析，避免被当成本地时间
  const normalized = TIMEZONE_PATTERN.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) {
    return EMPTY_TEXT
  }
  const datePart = `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`
  const timePart = `${pad2(date.getHours())}:${pad2(date.getMinutes())}`
  return `${datePart} ${timePart}`
}
