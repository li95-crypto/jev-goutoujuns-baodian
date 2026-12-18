# -*- coding: utf-8 -*-
"""V1.0：判断与起草共同使用的最近对话窗口——对话前五轮。

一轮按一来一回两条消息估算：五轮 = 最多最近 10 条消息（含我和对方）。
面板展示同一窗口；引擎把模型上下文上限也收紧到该窗口，避免只盯对方最新一句。
"""
from __future__ import annotations

RECENT_ROUNDS = 5
MESSAGES_PER_ROUND = 2
RECENT_MESSAGE_LIMIT = RECENT_ROUNDS * MESSAGES_PER_ROUND


def recent_dialogue(messages, rounds: int = RECENT_ROUNDS) -> list:
    """取最近 rounds 轮（最多 rounds*2 条），保持原顺序。"""
    limit = max(1, int(rounds)) * MESSAGES_PER_ROUND
    return list(messages or [])[-limit:]
