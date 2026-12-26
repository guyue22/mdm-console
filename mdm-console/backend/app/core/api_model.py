"""Pydantic v2 基类：JSON 一律 camelCase；`extra="forbid"`（硬拦明文 password 等未声明字段）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """所有请求/响应模型继承本类（见 development-standards §3.3 / AC-48）。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        str_strip_whitespace=True,
    )
