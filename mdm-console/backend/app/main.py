"""应用装配：create_app（settings 可注入）、lifespan（迁移→种子）、异常处理器、CORS、路由。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings, get_settings
from app.core.crypto import build_app_crypto
from app.core.exceptions import (
    CODE_FORBIDDEN,
    CODE_INTERNAL,
    CODE_NOT_FOUND,
    CODE_UNAUTHENTICATED,
    CODE_VALIDATION,
    MSG_FIELD_NOT_ALLOWED,
    MSG_FORBIDDEN,
    MSG_INTERNAL,
    MSG_NOT_FOUND,
    MSG_UNAUTHENTICATED,
    MSG_VALIDATION,
    AppError,
)
from app.core.response import error_body
from app.db.migrate import run_migrations
from app.db.seed import seed_all
from app.db.session import build_engine, build_session_factory
from app.modules.auth import api as auth_api
from app.modules.device import api as device_api
from app.modules.health import api as health_api
from app.modules.policy import api as policy_api
from app.modules.system.api import admins as admins_api
from app.modules.system.api import permissions as permissions_api
from app.modules.system.api import roles as roles_api

logger = logging.getLogger(__name__)

_MSG_METHOD_NOT_ALLOWED = "请求方法不被允许"

# Pydantic 错误类型 → 不回显输入值的中文提示（未知类型回落为通用文案）
_VALIDATION_MESSAGES: dict[str, str] = {
    "missing": "缺少必填字段",
    "extra_forbidden": MSG_FIELD_NOT_ALLOWED,
    "string_too_short": "长度不足",
    "string_too_long": "长度超出限制",
    "string_pattern_mismatch": "格式不正确",
    "string_type": "必须为字符串",
    "int_parsing": "必须为整数",
    "int_type": "必须为整数",
    "bool_parsing": "必须为布尔值",
    "bool_type": "必须为布尔值",
    "list_type": "必须为数组",
    "greater_than_equal": "数值低于允许下限",
    "less_than_equal": "数值超过允许上限",
    "json_invalid": "JSON 格式错误",
}
_LOC_KEYS = {"body", "query", "path", "header", "cookie"}


def _validation_errors(exc: RequestValidationError) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for raw in exc.errors():
        loc = [str(part) for part in raw.get("loc", ()) if str(part) not in _LOC_KEYS]
        field_name = ".".join(loc) or "body"
        message = _VALIDATION_MESSAGES.get(str(raw.get("type", "")), "参数不合法")
        items.append({"field": field_name, "message": message})
    return items


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=error_body(exc.code, exc.message, exc.data),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_body(
                CODE_VALIDATION, MSG_VALIDATION, {"errors": _validation_errors(exc)}
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = exc.status_code
        if status == 404:
            body = error_body(CODE_NOT_FOUND, MSG_NOT_FOUND)
        elif status == 401:
            body = error_body(CODE_UNAUTHENTICATED, MSG_UNAUTHENTICATED)
        elif status == 403:
            body = error_body(CODE_FORBIDDEN, MSG_FORBIDDEN)
        elif status in (405, 422):
            body = error_body(CODE_VALIDATION, _MSG_METHOD_NOT_ALLOWED)
        else:
            body = error_body(CODE_INTERNAL, MSG_INTERNAL)
        return JSONResponse(status_code=status, content=body)

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=error_body(CODE_INTERNAL, MSG_INTERNAL))


def create_app(settings: Settings | None = None, run_lifespan: bool = True) -> FastAPI:
    """构建 FastAPI 实例。

    - `settings` 可注入（测试用独立临时库 / 固定密钥对）。
    - `run_lifespan=False` 时不做迁移与种子（测试自行建表、造数）。
    - 非法配置（PEM、TOTP_ENC_KEY 等）在此处直接抛 ValueError → 启动失败。
    """
    settings = settings or get_settings()
    engine = build_engine(settings.DATABASE_URL)
    session_factory = build_session_factory(engine)
    crypto = build_app_crypto(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        run_migrations(settings.DATABASE_URL)
        seed_all(session_factory=session_factory, crypto=crypto, settings=settings)
        logger.info("startup complete: migrations + seed done")
        yield

    app = FastAPI(
        title="MDM Console API",
        version="0.1.0",
        description="Android 设备管理平台（MDM）管理后台 demo 后端",
        lifespan=lifespan if run_lifespan else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.crypto = crypto

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _register_exception_handlers(app)

    app.include_router(health_api.router)
    app.include_router(auth_api.router)
    app.include_router(permissions_api.router)
    app.include_router(roles_api.router)
    app.include_router(admins_api.router)
    app.include_router(device_api.device_portal_router)
    for router in device_api.management_routers:
        app.include_router(router)
    for router in policy_api.routers:
        app.include_router(router)
    return app


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


_configure_logging()
app: FastAPI = create_app()
