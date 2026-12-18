# -*- coding: utf-8 -*-
"""整条链的唯一入口（V1.0）：

    最近对话 ─┬─ 判断：默认 狗头军师（国内模型）→ 结构化 JSON → 归一成 answers
              └─ 可选：原版 Jev（7 道判断题 + 校准概率）——保留不删
         ↓ 按关系单选回复来源（恋爱宝典 / 厚黑学…）并按需加载 core + 命中场景
         ↓ 起草 3 条（国内/任意 OpenAI 兼容等；把判断小抄和加载到的片段喂进去）
         ↓ 排序：默认用同一个国内模型自评；Jev 模式仍由 Jev 排序
         ↓ 返回 candidates / best_index / scores / answers / reply_source / loaded_modules …

平台无关：悬浮窗、命令行 demo、预览都只调 analyze()。
"""
from __future__ import annotations

import os

try:
    from .draft import draft_candidates, draft_followups
    from .jev_client import JevError, ask
    from .judge import doghead
    from .providers import JUDGE_ENV, LLM_ENV
    from .questions import JUDGE_QUESTIONS, build_rank_question, build_state, guidance_text
    from .recent import RECENT_MESSAGE_LIMIT
    from .reply_packs import select_pack
except ImportError:  # 兼容直接跑脚本的老习惯
    from draft import draft_candidates, draft_followups
    from jev_client import JevError, ask
    from judge import doghead
    from providers import JUDGE_ENV, LLM_ENV
    from questions import JUDGE_QUESTIONS, build_rank_question, build_state, guidance_text
    from recent import RECENT_MESSAGE_LIMIT
    from reply_packs import select_pack

_REPLY_IDX = {"reply_a": 0, "reply_b": 1, "reply_c": 2}


def _add_usage(total: dict, one: dict | None) -> None:
    """两次 Jev 调用的 usage 相加（tokens、cost）；非数字的字段后来的盖掉前面的。"""
    for key, value in (one or {}).items():
        total[key] = total.get(key, 0) + value if isinstance(value, (int, float)) else value


def _env_judge_key(explicit: str | None) -> str:
    if explicit is not None:
        return explicit
    return os.environ.get(JUDGE_ENV, "") or os.environ.get(LLM_ENV, "")


def _judge_hint(raw: dict | None) -> str:
    """把狗头军师输出的方向词拼给本地检索做辅助命中（场景标签仍然是关键词）。"""
    raw = raw if isinstance(raw, dict) else {}
    pieces = []
    for key in ("emotion_first", "reply_direction", "best_action", "true_intent", "she_needs"):
        value = raw.get(key)
        if isinstance(value, str):
            pieces.append(value)
    return " ".join(pieces)


def analyze(messages: list, relationship: str, model: str | None = None,
            timeout: float = 30, context: int = 10, provider: str = "deepseek",
            base_url: str | None = None, reply_to: str | None = None, style: str = "",
            thinking: bool = False, jev_provider: str = "openrouter",
            jev_model: str | None = None, judge_engine: str = "doghead",
            judge_provider: str | None = None, judge_model: str | None = None,
            judge_base_url: str | None = None, judge_key: str | None = None,
            packs_root=None, reply_language: str | None = None, memory_text: str = "") -> dict:
    """messages: [(from, text)] 或 [(from, text, name)]，from ∈ {her, me}，最新在最后。

    judge_engine:
      - "doghead"（默认）：judge_provider/judge_model 缺省与起草相同（默认同一个国内模型）；
        设置里可单独指定不同的判断模型与 JUDGE_API_KEY。
      - "jev"：保留原版 Jev 判断 + Jev 排序，此时仍需 Jev 的 key（jev_provider/jev_model）。
    packs_root: 正常用项目 packs/；测试可指定临时目录。
    reply_language: 设置里的回复语言 zh / en（默认 zh）；en 时判断摘要方向与候选强制自然英语；zh 时强制自然中文。
    memory_text: 本机会话长期记忆（MemoryStore.format_for_prompt），注入判断、起草、排序作为事实参考。
    """
    engine = "jev" if str(judge_engine).lower() == "jev" else "doghead"
    # 判断与起草都结合「对话前五轮」（最多最近 10 条消息）；设置里的参考上下文只可调低，不会超过五轮。
    context = max(1, min(int(context or RECENT_MESSAGE_LIMIT), RECENT_MESSAGE_LIMIT))
    state = build_state(messages, relationship, keep=context, reply_to=reply_to)
    usage: dict = {}
    answers: dict = {}
    judged = False
    judge_raw: dict | None = None

    # ---------- 第一段：判断 ----------
    if engine == "doghead":
        try:
            judge_raw = doghead.ask_doghead(
                messages, relationship,
                provider=judge_provider or provider,
                model=judge_model or model,
                base_url=judge_base_url if judge_base_url is not None else base_url,
                api_key=_env_judge_key(judge_key), timeout=timeout, keep=context,
                reply_to=reply_to, thinking=False, output_language=reply_language,
                memory_text=memory_text,
            )
            answers = doghead.normalize_answers(judge_raw)
            judged = bool(answers) or bool(doghead.guidance_text(judge_raw))
        except Exception:
            # 判断失败不拖垮整条链：退回无判断直起草 + 默认内容包；不打印请求内容
            judge_raw, answers, judged = None, {}, False
    else:
        try:
            first = ask(state, dict(JUDGE_QUESTIONS), timeout=timeout,
                        provider=jev_provider, model=jev_model)
            answers = first.get("answers") or {}
            _add_usage(usage, first.get("usage"))
            judged = True
        except JevError:
            judged = False

    # ---------- 第二段：按关系单选来源 + 按需加载 ----------
    pack = select_pack(relationship, messages, judgment_hint=_judge_hint(judge_raw), root=packs_root)

    if engine == "doghead":
        draft_guidance = doghead.guidance_text(judge_raw) if judged else None
    else:
        draft_guidance = guidance_text(answers) if judged else None

    candidates = draft_candidates(
        messages, relationship, provider=provider, model=model, base_url=base_url,
        timeout=timeout, keep=context, reply_to=reply_to, style=style, thinking=thinking,
        guidance=draft_guidance, pack_text=pack["text"], pack_source=pack["source_label"],
        reply_language=reply_language, memory_text=memory_text,
    )
    if not candidates:  # 注入过滤可以把起草结果全扔掉
        raise JevError("起草结果没有可用候选回复")

    # ---------- 第三段：排序 ----------
    scores = [0.0, 0.0, 0.0]
    if engine == "doghead":
        best_index = 0
        if len(candidates) >= 2:
            try:
                ranked = doghead.rank_candidates(
                    messages, relationship, candidates,
                    provider=judge_provider or provider, model=judge_model or model,
                    base_url=judge_base_url if judge_base_url is not None else base_url,
                    api_key=_env_judge_key(judge_key), timeout=timeout, keep=context,
                    reply_to=reply_to, thinking=False, memory_text=memory_text,
                    topic_hint=doghead.topic_brief(judge_raw),
                )
                best_index = int(ranked.get("best_index", 0))
            except Exception:
                best_index = 0  # 排序失败按第一条推荐，判断照样显示
        if best_index not in range(len(candidates)):
            best_index = 0
    else:
        questions = {} if judged else dict(JUDGE_QUESTIONS)
        if len(candidates) >= 2:  # 起草只给了 1 条就没什么可排的，判断题照问
            questions.update(build_rank_question(candidates))
        if questions:
            try:
                second = ask(state, questions, timeout=timeout,
                             provider=jev_provider, model=jev_model)
            except JevError:
                if not judged:  # 老路只有这一次调用，挂了就是挂了
                    raise
                second = {}  # 判断还在，只是没排上序：下面按第一条推荐
            answers = {**answers, **(second.get("answers") or {})}
            _add_usage(usage, second.get("usage"))
        best_key = (answers.get("best_reply") or {}).get("choice")
        best_index = _REPLY_IDX.get(best_key, 0)
        if best_index >= len(candidates):
            best_index = 0
        probabilities = (answers.get("best_reply") or {}).get("probabilities") or {}
        for key, index in _REPLY_IDX.items():
            try:
                scores[index] = float(probabilities.get(key, 0.0))
            except (TypeError, ValueError):
                scores[index] = 0.0  # 脏数据一律按 0 处理

    return {
        "candidates": candidates,
        "best_index": best_index,
        "best_reply": candidates[best_index],
        "scores": scores,
        "answers": answers,
        "usage": usage,
        "reply_to": reply_to,
        "judge_engine": engine,
        # V1.0：来源写在候选上供界面标注
        "reply_source": pack["source_label"],
        "reply_pack": pack["id"],
        "reply_pack_status": pack["status"],
        "loaded_modules": pack["loaded"],
        "loaded_titles": pack["loaded_titles"],
        "matched_tags": pack["matched_tags"],
        "judgment_summary": doghead.summary_text(judge_raw) if engine == "doghead" else "",
        "topic": (answers.get("topic") or {}).get("value", "") if engine == "doghead" else "",
        "domain": (answers.get("domain") or {}).get("choice", "") if engine == "doghead" else "",
        "entities": (answers.get("entities") or {}).get("items", []) if engine == "doghead" else [],
        "reply_language": "en" if str(reply_language or "").strip().lower() in ("en", "english") else "zh",
    }


def analyze_followup(messages: list, relationship: str, model: str | None = None,
                     timeout: float = 60, context: int = 10, provider: str = "deepseek",
                     base_url: str | None = None, style: str = "", thinking: bool = False,
                     judge_provider: str | None = None, judge_model: str | None = None,
                     judge_base_url: str | None = None, judge_key: str | None = None,
                     reply_language: str | None = None, memory_text: str = "") -> dict:
    """最后一条是我且对方还没回复时：判断模型先识别话题 → 起草按会话内容找相关切入点的续聊备选。

    与 analyze() 区别：不假设对方刚说了什么，不生成“回复对方”的句子；只生成 me 现在可以自然发出去的续聊候选，
    不催回、不施压。仍然只用最近五轮（最多 10 条）+ 话题理解 + 长期记忆。"""
    context = max(1, min(int(context or RECENT_MESSAGE_LIMIT), RECENT_MESSAGE_LIMIT))
    recent = list(messages or [])[-context:]
    if not recent:
        raise JevError("没有对话内容，无法生成续聊话题")
    topic_info: dict = {}
    try:
        topic_info = doghead.analyze_topic(
            recent, provider=judge_provider or provider, model=judge_model or model,
            base_url=judge_base_url if judge_base_url is not None else base_url,
            api_key=_env_judge_key(judge_key), timeout=timeout, keep=context, memory_text=memory_text,
        )
    except Exception:
        topic_info = {}
    candidates = draft_followups(
        recent, relationship, provider=provider, model=model, base_url=base_url, timeout=timeout,
        keep=context, style=style, thinking=thinking, topic_info=topic_info,
        memory_text=memory_text, reply_language=reply_language,
    )
    if not candidates:
        raise JevError("续聊话题生成失败：没有可用候选")
    lang = "en" if str(reply_language or "").strip().lower() in ("en", "english") else "zh"
    return {
        "candidates": candidates,
        "best_index": 0,
        "best_reply": candidates[0],
        "scores": [0.0 for _ in candidates],
        "answers": {},
        "usage": {},
        "reply_to": None,
        "judge_engine": "doghead",
        "reply_source": "续聊话题",
        "reply_pack": "followup",
        "reply_pack_status": "generated",
        "loaded_modules": [],
        "loaded_titles": [],
        "matched_tags": [],
        "judgment_summary": "对方还没回复时，根据会话内容找一个相关话题自然续聊，不催回、不施压。",
        "topic": topic_info.get("topic", ""),
        "domain": topic_info.get("domain", ""),
        "entities": topic_info.get("entities", []),
        "reply_language": lang,
        "mode": "followup",
    }


if __name__ == "__main__":
    from unittest.mock import patch

    with patch("__main__.ask", return_value={"answers": {}, "usage": {}}), \
         patch("__main__.draft_candidates", return_value=[]), \
         patch("__main__.doghead.ask_doghead", side_effect=JevError("offline")):
        try:
            analyze([("her", "hello")], "friends")
            raise SystemExit("应当抛错")
        except JevError as exc:
            assert "没有可用候选" in str(exc)
    print("engine ok")
