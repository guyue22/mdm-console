"""统一响应封装：`{code, message, data}`（见 constitution §4.1）。"""

from __future__ import annotations

from typing import Any

from app.core.exceptions import CODE_SUCCESS, MSG_SUCCESS


def ok(data: Any = None) -> dict[str, Any]:
    return {"code": CODE_SUCCESS, "message": MSG_SUCCESS, "data": data}


def error_body(code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}
