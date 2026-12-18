# -*- coding: utf-8 -*-
"""查 GitHub 最新 Release，只拿版本号和链接。离线/限流/GFW 一律返回 None，绝不抛异常、绝不重试。

仓库地址来自设置里的 GitHub 地址库（settings.github_repo），不再写死；占位符/非法地址一律不查。"""
from __future__ import annotations

import json
import re
import urllib.request

_DEFAULT_REPO = "jev-chat/jev-chat-windows"  # 仅在没有地址库参数时兜底（自测/旧调用）
_PLACEHOLDER = "GITHUB_REPO_URL"
_REPO_RE = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+?)(?:\.git)?/?$", re.I)


def api_from_repo(repo: str | None) -> str | None:
    """GitHub 地址库 → releases/latest API。支持 https://github.com/owner/repo、owner/repo；
    占位符 GITHUB_REPO_URL、空串或非法地址返回 None，绝不发请求。"""
    value = str(repo or "").strip()
    if not value or value.upper() == _PLACEHOLDER:
        return None
    if "github.com" not in value.lower():
        parts = value.strip("/").split("/")
        if len(parts) != 2 or not all(parts):
            return None
        owner, name = parts
    else:
        m = _REPO_RE.match(value)
        if not m:
            return None
        owner, name = m.group(1), m.group(2)
    name = name[:-4] if name.lower().endswith(".git") else name
    if not owner or not name:
        return None
    return f"https://api.github.com/repos/{owner}/{name}/releases/latest"


def parse_version(v: str) -> tuple[int, ...] | None:
    """"1.2.3" / "V1.0.1" → (1, 2, 3) / (1, 0, 1)。前缀 V/v 兼容本项目版本号；
    哪一段不是纯数字（比如 "0.0.0-dev" 的 "0-dev"）就判不出来，返回 None——
    current 和 latest 标签统一走这条：不是正经版本号就别比了。"""
    text = str(v or "").strip()
    if text[:1] in ("V", "v"):
        text = text[1:]
    segs = text.split(".")
    if not segs or any(not seg.isdigit() for seg in segs):
        return None
    return tuple(int(s) for s in segs)


def check_latest(current: str, repo: str | None = None, timeout=6) -> tuple[str, str] | None:
    """current 不是纯数字版本（源码跑/开发版）→ 直接跳过，不发请求。
    repo 是占位符/非法地址 → 直接跳过。latest 比 current 严格新才返回 (最新版本号, Release 页链接)；
    否则/任何异常都是 None。"""
    cur = parse_version(current)
    if cur is None:
        return None
    api = api_from_repo(repo) if repo is not None else api_from_repo(_DEFAULT_REPO)
    if not api:
        return None
    try:
        req = urllib.request.Request(api, headers={
            "User-Agent": f"jev-chat-windows/{current}",
            "Accept": "application/vnd.github+json",
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
        tag = str(data.get("tag_name") or "")
        tag = tag[1:] if tag.startswith("v") else tag
        url = str(data.get("html_url") or "")
        latest = parse_version(tag)
        if latest is None or not url or latest <= cur:
            return None
        return tag, url
    except Exception:
        return None


if __name__ == "__main__":
    # 自测：不碰网络，monkeypatch urlopen。跑法：python -m app.update
    from io import BytesIO
    from unittest.mock import patch

    def _fake(payload):
        def _open(*a, **k):
            return BytesIO(json.dumps(payload).encode())
        return _open

    def _boom(*a, **k):
        raise OSError("offline")

    assert parse_version("1.2.3") == (1, 2, 3)
    assert parse_version("V1.0.1") == (1, 0, 1)
    assert parse_version("0.0.0-dev") is None
    assert parse_version("dev") is None
    assert api_from_repo("GITHUB_REPO_URL") is None
    assert api_from_repo("") is None
    assert api_from_repo("https://github.com/jev-chat/jev-chat-windows") == \
        "https://api.github.com/repos/jev-chat/jev-chat-windows/releases/latest"
    assert api_from_repo("https://github.com/jev-chat/jev-chat-windows.git") == \
        "https://api.github.com/repos/jev-chat/jev-chat-windows/releases/latest"
    assert api_from_repo("jev-chat/jev-chat-windows") == \
        "https://api.github.com/repos/jev-chat/jev-chat-windows/releases/latest"

    repo_ok = "https://github.com/jev-chat/jev-chat-windows"
    with patch("urllib.request.urlopen", _fake({"tag_name": "v9.9.9", "html_url": "https://x/release"})):
        assert check_latest("1.0.0", repo_ok) == ("9.9.9", "https://x/release")  # 新版本 → 元组

    with patch("urllib.request.urlopen", _fake({"tag_name": "v1.0.0", "html_url": "https://x/release"})):
        assert check_latest("1.0.0", repo_ok) is None  # 同版本 → None
        assert check_latest("1.5.0", repo_ok) is None  # 比 latest 还新 → None

    with patch("urllib.request.urlopen", _boom):
        assert check_latest("1.0.0", repo_ok) is None  # 网络错误 → None

    with patch("urllib.request.urlopen", _boom):
        assert check_latest("0.0.0-dev", repo_ok) is None  # 开发版：根本不该走到 urlopen
        assert check_latest("1.0.0", "GITHUB_REPO_URL") is None  # 占位符：也不该走到 urlopen

    print("app/update.py 自测通过")
