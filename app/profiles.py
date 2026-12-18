# -*- coding: utf-8 -*-
"""采集档案（V1.0.2）：把「采哪个窗口、哪块是消息区、什么颜色是我」从代码搬到本地 JSON。

一份档案 = 一个可自选的采集对象：微信 / QQ / 钉钉 / Telegram / 抖音网页 / 网页微信 / 用户自己标记的对象。
存 data/capture_profiles/<key>.json；内置模板第一次用到时落盘，用户可改；标记工具覆盖写回。
运行时由 to_chatapp() 变成 app.chatapps.ChatApp，ocr/who_said 那套照旧，只是策略来自档案。

字段（缺省都有合理默认）：
  key/name        唯一 id / 显示名
  exes            进程名列表（小写）；网页版是 chrome.exe/msedge.exe 等
  title_contains  标题必须包含的关键词（网页版区分站点/会话，空=不限）
  title_not       标题含这些词的一律跳过（网页版排除标签页标题）
  ocr             rapidocr / windows
  join            同一气泡多行的连接符
  me_rgb          [r,g,b] 我方气泡底色样本；标记工具取区域中位数
  me_tol          颜色容差（欧氏距离），默认 60
  fill_enabled    是否自动填入输入框（网页版 False：只出候选+手动复制）
  fixed_area      [x0,y0,x1,y1] 0~1 归一化消息区；None=用自动像素检测
  head_ratio      头部占消息区上方的比例（会话名区域），默认按自动检测
  marked          True=用户标记过（颜色/区域可信），False=内置模板猜测
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app import chatapps

_ENV_DIR = "JEV_CAPTURE_PROFILES"


def data_dir() -> Path:
    env = (os.environ.get(_ENV_DIR) or "").strip()
    return Path(env) if env else Path(__file__).resolve().parent.parent / "data" / "capture_profiles"


def _safe_key(key: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(key or ""))[:64]


def path_of(key: str) -> Path:
    return data_dir() / f"{_safe_key(key)}.json"


# 内置模板（V1.0.3）：只留微信一个，开箱即用；其它客户端/网页一律走「标记新对象」自定义框选。
# 用户标记过的档案存 data/capture_profiles/<key>.json，list_all 会把它们一并列出来。
_BUILTIN = {
    "wechat": dict(name="微信", exes=["weixin.exe", "wechat.exe"], title_contains="", title_not=[],
                   ocr="rapidocr", join="", me_rgb=[149, 236, 105], me_tol=60, fill_enabled=True,
                   fixed_area=None, marked=True),
}


def builtin_data() -> dict:
    """返回内置模板的深拷贝（带 key），不落盘。"""
    import copy
    return {k: dict(v, key=k) for k, v in _BUILTIN.items()}


def ensure_seeded() -> None:
    """第一次使用时把内置模板写盘，之后用户可改；已存在的绝不覆盖。"""
    data_dir().mkdir(parents=True, exist_ok=True)
    for key, data in builtin_data().items():
        p = path_of(key)
        if not p.exists():
            p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load(key: str) -> dict | None:
    p = path_of(key)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    data.setdefault("key", _safe_key(key))
    return data


def save(data: dict) -> bool:
    key = _safe_key(data.get("key") or "")
    if not key:
        return False
    data = dict(data)
    data["key"] = key
    try:
        data_dir().mkdir(parents=True, exist_ok=True)
        path_of(key).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


# 历史内置 key（v1.0.2 曾预置、v1.0.3 起删除）：磁盘上的旧文件不能再出现在下拉里
_LEGACY_BUILTIN = ("kakaotalk", "qq", "dingtalk", "telegram", "douyin_web", "wechat_web")


def prune_legacy() -> int:
    """删掉历史内置模板遗留的 json（不是用户自定义），让下拉只留微信 + 自定义档案。"""
    removed = 0
    for key in _LEGACY_BUILTIN:
        p = path_of(key)
        if p.exists():
            try:
                p.unlink()
                removed += 1
            except Exception:
                pass
    return removed


def list_all() -> list[dict]:
    """只列内置（微信）+ 用户标记的自定义档案；旧内置模板文件自动清理。"""
    ensure_seeded()
    prune_legacy()
    out, seen = [], set()
    for key in _BUILTIN:
        d = load(key)
        if d:
            out.append(d)
            seen.add(key)
    try:
        for p in sorted(data_dir().glob("*.json")):
            key = p.stem
            if key in seen or key in _LEGACY_BUILTIN:
                continue
            d = load(key)
            if d:
                out.append(d)
    except Exception:
        pass
    return out


def _is_me_from_data(data: dict):
    """按档案颜色样本生成 is_me 判定（RGB 欧氏距离 ≤ me_tol）。"""
    rgb = data.get("me_rgb") or [149, 236, 105]
    tol = float(data.get("me_tol") or 60)
    try:
        base = [int(rgb[0]), int(rgb[1]), int(rgb[2])]
    except Exception:
        base = [149, 236, 105]

    def is_me(bg) -> bool:
        return bool((int(bg[0]) - base[0]) ** 2 + (int(bg[1]) - base[1]) ** 2 +
                    (int(bg[2]) - base[2]) ** 2 <= tol * tol)

    return is_me


def to_chatapp(data: dict) -> chatapps.ChatApp:
    """档案 → ChatApp。消息区/头部固定坐标是可选覆盖，存在 attributes 上供 worker 用。"""
    import numpy as np
    area = data.get("fixed_area")
    fixed_area = tuple(float(v) for v in area) if area and len(area) == 4 else None
    return chatapps.ChatApp(
        key=data.get("key") or "custom",
        label=str(data.get("name") or data.get("key") or "自定义"),
        exes=tuple(str(e).lower() for e in (data.get("exes") or [])),
        main_title=str(data.get("title_contains") or ""),
        skip_titles=tuple(str(s) for s in (data.get("title_not") or [])),
        ocr=str(data.get("ocr") or "rapidocr"),
        join=str(data.get("join") or ""),
        is_me=_is_me_from_data(data),
        title_contains=str(data.get("title_contains") or ""),
        title_not=tuple(str(s) for s in (data.get("title_not") or [])),
        fixed_area=fixed_area,
        fill_enabled=bool(data.get("fill_enabled", True)),
        marked=bool(data.get("marked", False)),
        profile=data,
    )


def get(key: str | None) -> chatapps.ChatApp:
    """按 key 取档案；找不到先看内置模板（未落盘也能用），再退回内置 ChatApp（微信）。"""
    data = load(key or "") or builtin_data().get(key or "")
    if data:
        return to_chatapp(data)
    return chatapps.get(key)


def match_window(hwnd, exe: str, title: str, key: str | None = None):
    """窗口是否匹配某档案：进程名命中 + 标题包含/排除。返回 ChatApp 或 None。
    key 指定时只判这一份；否则按 list_all 顺序找第一个命中的。"""
    exe = str(exe or "").lower()
    title = str(title or "")
    candidates = [load(key) or builtin_data().get(key)] if key else list_all()
    for data in candidates:
        if not data:
            continue
        exes = tuple(str(e).lower() for e in (data.get("exes") or []))
        contains = str(data.get("title_contains") or "")
        web = bool(data.get("web", False))
        exe_ok = (not exes) or (exe in exes)
        title_ok = (not contains) or (contains in title)
        if web:
            # 网页档案：标题含站点名 + 进程是常见浏览器（含国产/猎豹等，见 exes 列表）
            if not (title_ok and exe_ok):
                continue
        else:
            # 桌面档案：进程名命中；主窗口标题若设了也必须命中
            if not (exe_ok and title_ok):
                continue
        if any(str(s) and str(s) in title for s in (data.get("title_not") or [])):
            continue
        return to_chatapp(data)
    return None


if __name__ == "__main__":
    import numpy as np
    ensure_seeded()
    rows = list_all()
    print(f"采集档案 {len(rows)} 份：")
    for d in rows:
        print(f"  {d['key']:12} {d['name']:16} exes={d['exes']} 标记={d.get('marked')} 填入={d.get('fill_enabled')}")
    app = get("wechat")
    assert app.is_me(np.array([149, 236, 105])) and not app.is_me(np.array([254, 229, 0]))
    print("profiles ok")
