"""Alembic 程序化入口：启动时执行 `upgrade head`（lifespan 调用）。"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
ALEMBIC_DIR = BACKEND_DIR / "alembic"


def make_alembic_config(database_url: str) -> Config:
    """构建 Alembic 配置：脚本目录指向 backend/alembic，连接串由 settings 决定。"""
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    # ConfigParser 会把 % 当插值语法，URL 中的 % 需转义
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def run_migrations(database_url: str) -> None:
    command.upgrade(make_alembic_config(database_url), "head")
