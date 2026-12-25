"""数据库种子数据（幂等，按标志位/唯一键判断）。

- 内置角色「管理员」(is_builtin + is_admin)、内置角色「默认角色」(is_builtin + is_default)。
- 演示账号 `admin`（仅 `SEED_DEMO_ACCOUNTS=true` 时创建；口令以 Argon2id 哈希落库）。
- 幂等依据：角色按标志位查（名称可被管理员改），账号按 username 查。
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core import clock
from app.core.config import Settings
from app.core.crypto import AppCrypto
from app.models import AdminUser, Role
from app.models.enums import AdminStatus

logger = logging.getLogger(__name__)

ADMIN_ROLE_NAME = "管理员"
ADMIN_ROLE_DESCRIPTION = "内置管理员角色：拥有全部接口权限"
DEFAULT_ROLE_NAME = "默认角色"
DEFAULT_ROLE_DESCRIPTION = "新建账号未指定角色时自动绑定"

DEMO_ADMIN_USERNAME = "admin"
DEMO_ADMIN_DISPLAY_NAME = "系统管理员"
DEMO_ADMIN_PASSWORD = "Admin@12345"


def seed_all(
    *,
    session_factory: sessionmaker[Session],
    crypto: AppCrypto,
    settings: Settings,
) -> None:
    now = clock.now()
    with session_factory() as db:
        admin_role = db.scalar(select(Role).where(Role.is_admin.is_(True)))
        if admin_role is None:
            admin_role = Role(
                name=ADMIN_ROLE_NAME,
                description=ADMIN_ROLE_DESCRIPTION,
                is_builtin=True,
                is_admin=True,
                is_default=False,
                created_at=now,
                updated_at=now,
            )
            db.add(admin_role)
            db.flush()
            logger.info("seed: builtin admin role created")

        default_role = db.scalar(select(Role).where(Role.is_default.is_(True)))
        if default_role is None:
            default_role = Role(
                name=DEFAULT_ROLE_NAME,
                description=DEFAULT_ROLE_DESCRIPTION,
                is_builtin=True,
                is_admin=False,
                is_default=True,
                created_at=now,
                updated_at=now,
            )
            db.add(default_role)
            db.flush()
            logger.info("seed: builtin default role created")

        if settings.SEED_DEMO_ACCOUNTS:
            existing = db.scalar(
                select(AdminUser).where(AdminUser.username == DEMO_ADMIN_USERNAME)
            )
            if existing is None:
                db.add(
                    AdminUser(
                        username=DEMO_ADMIN_USERNAME,
                        display_name=DEMO_ADMIN_DISPLAY_NAME,
                        password_hash=crypto.hasher.hash(DEMO_ADMIN_PASSWORD),
                        role_id=admin_role.id,
                        status=AdminStatus.ACTIVE,
                        totp_secret=None,
                        totp_bound_at=None,
                        last_totp_step=None,
                        failed_login_count=0,
                        locked_until=None,
                        auth_version=0,
                        last_login_at=None,
                        created_at=now,
                        updated_at=now,
                    )
                )
                logger.info("seed: demo admin account created (username=%s)", DEMO_ADMIN_USERNAME)

        db.commit()
