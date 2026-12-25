"""密码规则校验（AC-19 / AC-25 / AC-30 / AC-50）。

失败一律 422 / 1001，`data.errors` 写字段级原因。
"""

from __future__ import annotations

import re
from typing import Any

from app.core.constants import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH
from app.core.exceptions import (
    CODE_VALIDATION,
    MSG_PWD_CHARSET,
    MSG_PWD_EQUALS_USERNAME,
    MSG_PWD_LENGTH,
    MSG_PWD_SAME_AS_OLD,
    MSG_VALIDATION,
    AppError,
)

_HAS_LETTER = re.compile(r"[A-Za-z]")
_HAS_DIGIT = re.compile(r"[0-9]")


def validate_password(
    password: str,
    *,
    username: str,
    field: str,
    old_password: str | None = None,
) -> None:
    """校验密码规则；不通过抛 AppError(1001, 422) 并带字段级原因。"""
    messages: list[str] = []
    if not (PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH):
        messages.append(MSG_PWD_LENGTH)
    if not (_HAS_LETTER.search(password) and _HAS_DIGIT.search(password)):
        messages.append(MSG_PWD_CHARSET)
    if username and password.lower() == username.lower():
        messages.append(MSG_PWD_EQUALS_USERNAME)
    if old_password is not None and password == old_password:
        messages.append(MSG_PWD_SAME_AS_OLD)
    if messages:
        errors: list[dict[str, Any]] = [{"field": field, "message": text} for text in messages]
        raise AppError(CODE_VALIDATION, MSG_VALIDATION, 422, {"errors": errors})
