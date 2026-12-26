"""应用配置（pydantic-settings）。

字段名 = 环境变量名（全大写自动映射）；默认值仅供本地演示，生产必须用环境变量覆盖。
见 plan §2 决策 1 与 spec §12。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",
        case_sensitive=True,
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # ---- 数据库 ----
    DATABASE_URL: str = "sqlite:///./mdm.db"

    # ---- JWT ----
    JWT_SECRET: str = "mdm-console-demo-jwt-secret-change-in-prod"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    MFA_TOKEN_EXPIRE_SECONDS: int = 300

    # ---- 种子数据 ----
    SEED_DEMO_ACCOUNTS: bool = True

    # ---- Argon2id 参数 ----
    ARGON2_MEMORY_COST: int = 65536
    ARGON2_TIME_COST: int = 3
    ARGON2_PARALLELISM: int = 4

    # ---- 密钥与密码传输 ----
    TOTP_ENC_KEY: str = ""
    RSA_PRIVATE_KEY_PEM: str = ""
    RSA_PUBLIC_KEY_PEM: str = ""
    RSA_KEY_BITS: int = 2048
    CREDENTIAL_TS_SKEW_SECONDS: int = 120
    CREDENTIAL_NONCE_TTL_SECONDS: int = 600

    # ---- CORS ----
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---- 003 设备心跳与在线状态 ----
    HEARTBEAT_INTERVAL_SECONDS: int = Field(default=60, ge=10, le=3600)
    HEARTBEAT_ONLINE_TTL_SECONDS: int = Field(default=90, ge=10, le=3600)

    @model_validator(mode="after")
    def _check_heartbeat_ttl(self) -> Settings:
        """AC-16：在线 TTL 必须 ≥ 心跳间隔，配置非法时构造即失败（应用不启动）。"""
        if self.HEARTBEAT_ONLINE_TTL_SECONDS < self.HEARTBEAT_INTERVAL_SECONDS:
            raise ValueError(
                "HEARTBEAT_ONLINE_TTL_SECONDS 必须大于或等于 HEARTBEAT_INTERVAL_SECONDS"
            )
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def access_token_expire_seconds(self) -> int:
        return self.ACCESS_TOKEN_EXPIRE_MINUTES * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
