# -*- coding: utf-8 -*-
"""读取本机 WorkBuddy 桥（tools/workbuddy_bridge.mjs）写下的回环连接信息。

桥进程复用本机 dsh-connect-workbuddy 插件导出：用当前已登录的 WorkBuddy 账号起 OpenAI 兼容
loopback shim，token 每次启动随机生成，只在 %TEMP% 的临时文件里交给本机回环使用；不写入
config.json / 注册表 / 日志。文件不存在或不是回环地址时一律视为桥未运行。
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

BRIDGE_ENV = "JEV_WORKBUDDY_BRIDGE"
DEFAULT_MODEL = "deepseek-v4.1-flash"
INFO_FILENAME = "jev-workbuddy-bridge.json"


def bridge_info_path() -> Path:
    override = (os.environ.get(BRIDGE_ENV) or "").strip()
    if override:
        return Path(override)
    # Python 的 tempfile.gettempdir() 在受限 ACL 下可能跳过 TEMP 回退到 cwd；优先直接用 TEMP/TMP
    # 与 Node 的 os.tmpdir() 对齐（本机 TEMP = C:\Users\admin\AppData\Local\Temp）。
    for name in ("TEMP", "TMP"):
        value = (os.environ.get(name) or "").strip()
        if value and Path(value).is_dir():
            return Path(value) / INFO_FILENAME
    return Path(tempfile.gettempdir()) / INFO_FILENAME


def read_bridge_info() -> dict | None:
    """返回 {base_url, token, models, region, default_model}；不可用/不合法返回 None。"""
    try:
        data = json.loads(bridge_info_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    base = str(data.get("base_url") or "").rstrip("/")
    token = str(data.get("token") or "")
    if not token or not (base.startswith("http://127.0.0.1:") or base.startswith("http://localhost:")
                         or base.startswith("http://[::1]:")):
        return None
    models = [str(m) for m in data.get("models", []) if str(m).strip()] if isinstance(data.get("models"), list) else []
    default = str(data.get("default_model") or "").strip()
    if not default:
        default = DEFAULT_MODEL if (not models or DEFAULT_MODEL in models) else models[0]
    return {"base_url": base, "token": token, "models": models, "region": str(data.get("region") or "cn"),
            "default_model": default, "pid": data.get("pid")}


def available() -> bool:
    return read_bridge_info() is not None


def default_model() -> str:
    info = read_bridge_info() or {}
    return str(info.get("default_model") or DEFAULT_MODEL)
