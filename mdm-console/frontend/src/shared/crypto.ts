/**
 * 加密凭证唯一入口（见 001 spec §8.3 / §9.3、dev standards §4.5）。
 * 只使用浏览器原生 Web Crypto（crypto.subtle），不引入任何第三方加密库。
 *
 * 红线：
 * - 任何页面/组件都不得直接调用 crypto.subtle 或手拼信封 JSON，一律走本文件。
 * - 非安全上下文（非 localhost 的 http）下 crypto.subtle 不可用，直接抛错，绝不降级发送明文。
 */
import { getPublicKey as fetchPublicKey } from "@/modules/auth/api"
import { ApiError } from "@/shared/http"
import type { CredentialEnvelope, PasswordPurpose, PublicKeyResponse } from "@/shared/types"

/** 加密凭证无效或已过期（见 000 constitution §4.1） */
export const CREDENTIAL_INVALID_CODE = 1007

const EXPECTED_ALGORITHM = "RSA-OAEP-256"
const NONCE_BYTE_LENGTH = 16
/** btoa 分块大小：避免 String.fromCharCode 参数过多导致栈溢出 */
const BINARY_CHUNK_SIZE = 0x8000

/** 按 keyId 缓存公钥；forceRefresh 时丢弃（见 AC-64） */
let cachedPublicKey: PublicKeyResponse | null = null
/** 与公钥配套的已导入 CryptoKey（仅在 keyId 一致时复用） */
let cachedCryptoKey: { keyId: string; key: CryptoKey } | null = null

function assertSecureContext(): void {
  const hasSubtle =
    typeof globalThis.crypto !== "undefined" && typeof globalThis.crypto.subtle !== "undefined"
  const isSecure = typeof window !== "undefined" && window.isSecureContext
  if (!isSecure || !hasSubtle) {
    throw new ApiError(-1, "当前环境不支持加密传输，请通过 localhost 或 HTTPS 访问")
  }
}

function bytesToBase64(bytes: Uint8Array): string {
  let binary = ""
  for (let offset = 0; offset < bytes.length; offset += BINARY_CHUNK_SIZE) {
    const chunk = bytes.subarray(offset, offset + BINARY_CHUNK_SIZE)
    binary += String.fromCharCode(...chunk)
  }
  return btoa(binary)
}

function base64ToBytes(base64: string): Uint8Array {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  return bytes
}

function bytesToBase64Url(bytes: Uint8Array): string {
  return bytesToBase64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "")
}

/** PEM → SPKI DER 字节（去掉首尾标记行与换行） */
function pemToBytes(pem: string): Uint8Array {
  const body = pem
    .replace(/-----BEGIN [^-]+-----/g, "")
    .replace(/-----END [^-]+-----/g, "")
    .replace(/\s+/g, "")
  if (!body) {
    throw new ApiError(-1, "服务端公钥格式异常，请稍后重试")
  }
  return base64ToBytes(body)
}

/**
 * 获取当前 RSA 公钥（默认按 keyId 缓存）。
 * @param forceRefresh true 时忽略缓存重新拉取（收到 1007 / 密钥轮换时使用）
 */
export async function getPublicKey(forceRefresh = false): Promise<PublicKeyResponse> {
  if (!forceRefresh && cachedPublicKey) {
    return cachedPublicKey
  }
  const response = await fetchPublicKey()
  if (response.algorithm !== EXPECTED_ALGORITHM) {
    throw new ApiError(-1, "服务端公钥算法不受支持，无法安全提交密码")
  }
  cachedPublicKey = response
  return response
}

async function getCryptoKey(forceRefresh = false): Promise<CryptoKey> {
  const info = await getPublicKey(forceRefresh)
  if (cachedCryptoKey && cachedCryptoKey.keyId === info.keyId) {
    return cachedCryptoKey.key
  }
  const key = await crypto.subtle.importKey(
    "spki",
    pemToBytes(info.publicKey),
    { name: "RSA-OAEP", hash: "SHA-256" },
    false,
    ["encrypt"],
  )
  cachedCryptoKey = { keyId: info.keyId, key }
  return key
}

function randomNonce(): string {
  const randomBytes = crypto.getRandomValues(new Uint8Array(NONCE_BYTE_LENGTH))
  return bytesToBase64Url(randomBytes)
}

/**
 * 生成密码加密信封（RSA-OAEP-SHA256 → Base64），返回值直接填入密文字段。
 * 明文密码只存在于本次调用的局部变量中，不落任何持久化。
 */
export async function encryptCredential(purpose: PasswordPurpose, password: string): Promise<string> {
  assertSecureContext()
  const cryptoKey = await getCryptoKey()
  const envelope: CredentialEnvelope = {
    purpose,
    password,
    ts: Date.now(),
    nonce: randomNonce(),
  }
  const plaintext = new TextEncoder().encode(JSON.stringify(envelope))
  const cipherBuffer = await crypto.subtle.encrypt({ name: "RSA-OAEP" }, cryptoKey, plaintext)
  return bytesToBase64(new Uint8Array(cipherBuffer))
}

/**
 * 对「加密 + 提交」整体做 1007 重试：捕获 code=1007 → 重取公钥 → 重试一次。
 * 由于 fn 内部自行调用 encryptCredential，重试会使用新公钥与新 nonce（不会重放 nonce）。
 */
export async function withCredentialRetry<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn()
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== CREDENTIAL_INVALID_CODE) {
      throw error
    }
  }
  await getPublicKey(true)
  try {
    return await fn()
  } catch (retryError) {
    if (retryError instanceof ApiError && retryError.code === CREDENTIAL_INVALID_CODE) {
      throw new ApiError(CREDENTIAL_INVALID_CODE, "安全凭证已过期，请重试")
    }
    throw retryError
  }
}
