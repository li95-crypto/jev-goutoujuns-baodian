# -*- coding: utf-8 -*-
"""回复内容包：按关系单选合适的来源，并按最近消息 + 判断结果按需加载最小片段。

V1.0 只做本地检索（关键词/标签），不把整本内容塞进提示词：
  1. route_pack(relationship) 按 manifest.relationships 只选一个合适的包；
  2. select_pack(...) 永远加载 core，再从 scenarios 中挑命中标签的 1~2 个片段；
  3. 没命中时只用 manifest.default_scenarios 里的兜底片段，并受 max_chars 预算限制。

后续用户给厚黑学/自定义文本时，只要往 packs/<id>/ 里放 manifest + md 即可，不用改代码。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

MAX_DEFAULT_MODULES = 2
MAX_DEFAULT_CHARS = 2200


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    return Path(__file__).resolve().parent.parent


def builtin_packs_root() -> Path:
    """内置包在项目/exe 的 packs/；可用 JEV_PACKS_DIR 指向另一套做实验。"""
    override = os.environ.get("JEV_PACKS_DIR", "").strip()
    return Path(override) if override else project_root() / "packs"


def _norm(text) -> str:
    return " ".join(str(text or "").strip().lower().replace("_", " ").split())


def iter_manifests(root=None) -> list[tuple[Path, dict]]:
    """所有带 manifest.json 的子目录，按 priority 从高到低。坏 manifest 跳过而不是炸掉整个程序。"""
    base = Path(root) if root else builtin_packs_root()
    if not base.is_dir():
        return []
    packs: list[tuple[Path, dict]] = []
    for manifest_path in sorted(base.glob("*/manifest.json")):
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("id"):
            packs.append((manifest_path.parent, data))
    packs.sort(key=lambda item: -float(item[1].get("priority", 0) or 0))
    return packs


def route_pack(relationship, root=None):
    """关系 -> 唯一合适的包。先精确/包含匹配非 fallback 包，最后才用 fallback 通用包。"""
    key = _norm(relationship)
    fallback = None
    for folder, manifest in iter_manifests(root):
        if manifest.get("fallback"):
            fallback = fallback or (folder, manifest)
            continue
        rel = manifest.get("relationships") or {}
        exact = {_norm(x) for x in rel.get("exact", [])}
        contains = [_norm(x) for x in rel.get("contains", []) if _norm(x)]
        if key in exact or any(token in key for token in contains):
            return folder, manifest
    return fallback or (None, None)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _message_text(messages, keep: int = 8) -> str:
    texts: list[str] = []
    for item in list(messages or [])[-keep:]:
        if isinstance(item, dict):
            text = item.get("text")
        elif len(item) >= 2:
            text = item[1]
        else:
            continue
        if text:
            texts.append(str(text))
    return "\n".join(texts)


def select_pack(relationship, messages=None, judgment_hint: str = "", root=None,
                max_modules: int | None = None, max_chars: int | None = None) -> dict:
    """返回 {id,name,source_label,status,text,loaded,loaded_titles,matched_tags}。

    只加载：core + 命中标签的至多 max_modules 个场景片段。没有任何命中时退回 default_scenarios。
    找不到包时返回空 text，调用方仍可照常起草（不会因为缺包而中断）。
    """
    folder, manifest = route_pack(relationship, root)
    if folder is None or manifest is None:
        return {"id": "", "name": "通用", "source_label": "通用", "status": "missing",
                "text": "", "loaded": [], "loaded_titles": [], "matched_tags": []}

    budget = int(max_chars if max_chars is not None else manifest.get("max_chars", MAX_DEFAULT_CHARS))
    limit = int(max_modules if max_modules is not None else manifest.get("max_modules", MAX_DEFAULT_MODULES))
    limit = max(0, min(limit, 4))

    core_text = _read_text(folder / str(manifest.get("core", "core.md")))
    parts: list[str] = []
    loaded: list[str] = []
    titles: list[str] = []
    used = 0
    if core_text:
        core_text = core_text[:budget].rstrip()
        parts.append(core_text)
        loaded.append("core")
        used = len(core_text)

    scenarios = manifest.get("scenarios") or {}
    haystack = (_message_text(messages) + "\n" + str(judgment_hint or "")).lower()
    ranked: list[tuple[int, float, str, dict, list[str]]] = []
    for sid, spec in scenarios.items():
        if not isinstance(spec, dict):
            continue
        tags = [str(tag).lower() for tag in spec.get("tags", []) if str(tag).strip()]
        hits = [tag for tag in tags if tag in haystack]
        if hits:
            ranked.append((len(hits), float(spec.get("priority", 0) or 0), sid, spec, hits))
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2]))

    chosen: list[tuple[str, dict, list[str]]] = [(sid, spec, hits) for _, _, sid, spec, hits in ranked[:limit]]
    if not chosen:
        for sid in manifest.get("default_scenarios", [])[:limit]:
            spec = scenarios.get(sid)
            if isinstance(spec, dict):
                chosen.append((sid, spec, []))

    matched_tags: list[str] = []
    for sid, spec, hits in chosen:
        remaining = budget - used
        if remaining <= 80:
            break
        body = _read_text(folder / str(spec.get("file", "")))
        if not body:
            continue
        title = str(spec.get("title") or sid)
        header = f"### 场景：{title}\n"
        block = (header + body)[:remaining].rstrip()
        parts.append(block)
        loaded.append(sid)
        titles.append(title)
        matched_tags.extend(t for t in hits if t not in matched_tags)
        used += len(block) + 2

    return {
        "id": manifest["id"],
        "name": str(manifest.get("name") or manifest["id"]),
        "source_label": str(manifest.get("source_label") or manifest.get("name") or manifest["id"]),
        "status": str(manifest.get("status") or "ready"),
        "text": "\n\n".join(parts),
        "loaded": loaded,
        "loaded_titles": titles,
        "matched_tags": matched_tags,
    }


if __name__ == "__main__":
    root = builtin_packs_root()
    assert route_pack("恋人", root)[1]["id"] == "lianai-baodian"
    assert route_pack("同事", root)[1]["id"] == "houheixue-pingji"
    assert route_pack("上级领导", root)[1]["id"] == "houheixue-xiangshang"
    picked = select_pack("恋人", [("her", "我真的很生气，你又不理我")], root=root)
    assert picked["source_label"] == "恋爱宝典" and "conflict" in picked["loaded"]
    assert len(picked["loaded"]) <= 3
    print("reply_packs ok")
