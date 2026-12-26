"""业务异常与错误码/文案常量（唯一来源；禁止在别处写字面量错误码或文案）。

错误码见 `specs/000-constitution.md` §4.1；文案见 `specs/001-auth-rbac/spec.md` §6/§8。
"""

from __future__ import annotations

from typing import Any

# ---- 错误码 ----
CODE_SUCCESS = 0
CODE_VALIDATION = 1001  # 422
CODE_UNAUTHENTICATED = 1002  # 401
CODE_FORBIDDEN = 1003  # 403
CODE_NOT_FOUND = 1004  # 404
CODE_CONFLICT = 1005  # 409
CODE_BUSINESS = 1006  # 400
CODE_CREDENTIAL_INVALID = 1007  # 400
CODE_INTERNAL = 5000  # 500

# ---- 通用文案 ----
MSG_SUCCESS = "success"
MSG_VALIDATION = "参数校验失败"
MSG_UNAUTHENTICATED = "未认证或凭证无效"
MSG_SESSION_EXPIRED = "登录已失效，请重新登录"
MSG_MFA_INVALID = "验证已失效，请重新登录"
MSG_FORBIDDEN = "无权限"
MSG_NOT_FOUND = "资源不存在"
MSG_INTERNAL = "服务器内部错误"
MSG_CREDENTIAL_INVALID = "加密凭证无效或已过期"

# ---- 认证 ----
MSG_BAD_CREDENTIALS = "用户名或密码错误"
MSG_ACCOUNT_DISABLED = "账号已被禁用"
MSG_TOTP_FAILED = "验证码错误或已过期"
MSG_CURRENT_PASSWORD_WRONG = "当前密码不正确"

# ---- 管理员 / 角色 ----
MSG_ADMIN_NOT_FOUND = "管理员不存在"
MSG_ROLE_NOT_FOUND = "角色不存在"
MSG_USERNAME_EXISTS = "用户名已存在"
MSG_ROLE_NAME_EXISTS = "角色名称已存在"
MSG_ROLE_ADMIN_IMMUTABLE = "内置管理员角色不可修改"
MSG_ROLE_BUILTIN_UNDELETABLE = "内置角色不可删除"
MSG_ROLE_IN_USE = "该角色下仍有账号，无法删除"
MSG_CANNOT_OPERATE_SELF = "不可对当前登录账号执行该操作"
MSG_CANNOT_CHANGE_OWN_ROLE = "不可修改当前登录账号的角色"
MSG_LAST_ADMIN_PROTECTED = "系统必须保留至少一个可用的管理员角色账号"

# ---- 参数校验细化文案（1001 的字段级 message） ----
MSG_PWD_LENGTH = "密码长度需为 8-64 位"
MSG_PWD_CHARSET = "密码需同时包含字母与数字"
MSG_PWD_EQUALS_USERNAME = "密码不得与用户名相同"
MSG_PWD_SAME_AS_OLD = "新密码不得与当前密码相同"
MSG_UNKNOWN_PERMISSION = "存在未登记的权限键"
MSG_FIELD_NOT_ALLOWED = "不允许的字段（不接受未声明字段或明文密码）"

# ---- 002 设备注册与分组 ----
MSG_ENROLLMENT_TOKEN_INVALID = "注册令牌无效或已过期"
MSG_DEVICE_ID_EXISTS = "设备标识已存在"
MSG_DEVICE_TOKEN_INVALID = "设备令牌无效或已失效"
MSG_GROUP_HAS_DEVICES = "该分组下仍有设备，无法删除"
MSG_DEVICE_RETIRED = "已退役设备不可再启用"
MSG_DEVICE_NOT_FOUND = "设备不存在"
MSG_DEVICE_GROUP_NOT_FOUND = "分组不存在"
MSG_ENROLLMENT_TOKEN_NOT_FOUND = "注册令牌不存在"
MSG_DEVICE_GROUP_MEMBER_NOT_FOUND = "设备不在该分组中"
MSG_INVALID_RULE_JSON = "ruleJson 必须为合法 JSON 且不超过 4096 字节"
MSG_TOKEN_NAME_EXISTS = "注册令牌名称已存在"
MSG_DEVICE_GROUP_NAME_EXISTS = "分组名称已存在"

# ---- 003 设备心跳与在线状态 ----
MSG_DEVICE_NOT_HEARTBEATABLE = "设备已禁用或退役，无法模拟心跳"

# ---- 004 策略管理与冲突检测 ----
MSG_POLICY_NAME_EXISTS = "策略名称已存在"
MSG_POLICY_NOT_FOUND = "策略不存在"
MSG_POLICY_BAD_TRANSITION = "当前状态不允许该操作"
MSG_POLICY_BODY_UNKNOWN_FIELD = "策略体包含未知字段"
MSG_POLICY_BODY_EMPTY = "策略体至少包含一个控制项"
MSG_POLICY_ASSIGNMENT_NOT_FOUND = "策略分配不存在"


class AppError(Exception):
    """业务异常：由 main.py 的异常处理器统一转成 `{code, message, data}`。"""

    def __init__(
        self,
        code: int,
        message: str,
        http_status: int = 400,
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.data = data
