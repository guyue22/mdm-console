"""跨模块共享的业务常量（单一来源，禁止散落魔法数字）。"""

from __future__ import annotations

# ---- 登录保护（spec §6 / AC-05、AC-06） ----
MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCK_DURATION_MINUTES = 15

# ---- TOTP（spec §6 / AC-11~AC-16） ----
TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
TOTP_ALGORITHM = "SHA1"
TOTP_ISSUER = "MDM Console"
TOTP_DRIFT_STEPS = 1  # 允许 ±1 步
MFA_MAX_ATTEMPTS = 5  # 同一 mfaToken 连续输错 5 次即作废

# ---- 密码规则（AC-19 / AC-25 / AC-30 / AC-50） ----
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 64
