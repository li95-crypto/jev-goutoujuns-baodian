# -*- coding: utf-8 -*-
"""界面文案翻译（V1.0 精简语言）。

语言选项只有三种：
  - system：跟随当前系统语言（中文系统 → 简体中文，其它系统 → English）
  - zh：简体中文（默认）
  - en：English
默认中文；环境变量 `JEVCHAT_LANG` 仍可在启动时覆盖（zh / en / system）。
用法：界面文案包一层 `T("采集中")`；查不到英文时原样返回中文，不会崩。
"""
from __future__ import annotations

import os

from app import settings

DEFAULT_LANGUAGE = "zh"
LANGUAGES = [("跟随系统", "system"), ("简体中文", "zh"), ("English", "en")]


def system_language() -> str:
    """当前系统 UI 语言：中文系统返回 zh，其它一律回退 en（本程序只提供中/英）。"""
    try:
        if os.name == "nt":
            import ctypes
            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            primary = langid & 0x03FF  # LANG_CHINESE = 0x04
            return "zh" if primary == 0x04 else "en"
    except Exception:
        pass
    loc = (os.environ.get("LANG") or os.environ.get("LC_ALL") or os.environ.get("LANGUAGE") or "").lower()
    return "zh" if loc.startswith("zh") else "en"


def selected_language() -> str:
    """设置里保存的选项原文：system / zh / en；无效或缺失按默认 zh。"""
    try:
        raw = str(settings.language() or DEFAULT_LANGUAGE).strip().lower()
    except Exception:
        raw = DEFAULT_LANGUAGE
    return raw if raw in ("system", "zh", "en") else DEFAULT_LANGUAGE


def _resolve(choice: str) -> str:
    """把选项解析成实际显示语言（只返回 zh 或 en）。"""
    value = (choice or "").strip().lower()
    if value == "system":
        return system_language()
    if value in ("en", "english"):
        return "en"
    return "zh"


EN = {
    # Title bar / capture switch
    "采集中": "Capturing",
    "已暂停": "Paused",
    "开启或暂停采集": "Start or pause capture",
    "设置": "Settings",
    "最小化": "Minimize",
    "关闭助手": "Close assistant",
    "关闭更新提示": "Dismiss update notice",
    "前往设置": "Open settings",
    "返回": "Back",
    "返回回复建议": "Back to reply suggestions",
    # Main panel
    "回复建议": "Reply suggestions",
    "推荐回复": "Recommended reply",
    "复制这条回复": "Copy this reply",
    "填入": "Fill",
    "填入 {reply}": "Fill {reply}",
    "当前会话": "Current chat",
    "跟随": "Following",
    "浏览中": "Browsing",
    "尚未识别到会话": "No chat recognized yet",
    "聊天窗口切到哪个会话这里就跟到哪个；也可以自己选一个，只看它的记录和建议":
        "Follows whichever chat is active in the chat window. You can also pick another chat just to view its log and suggestions.",
    "回复对象": "Reply to",
    "三条候选都按这个人来写；不选就跟着最近说话的那位":
        "All three drafts are written for this person. If unset, uses the most recent speaker.",
    "填入时在开头加「@名字 」。只是普通文字，不会变成真正的 @":
        "Prefixes the draft with '@Name '. Plain text only; it is not a real mention.",
    "对话参考": "Conversation reference",
    "对话参考 · 回复给 {name}": "Conversation reference · Reply to {name}",
    "正在浏览「{name}」，只看不填；切回这个会话才能用。":
        "Viewing '{name}' only; filling is disabled. Switch back to this chat to use it.",
    "根据当前聊天片段推测，可能理解有偏差。紧张度为 0–9 的参考评分。":
        "Inferred from the visible chat only; may be inaccurate. Tension is a 0-9 reference score.",
    "等待对方的新消息": "Waiting for their next message",
    "保持聊天窗口打开。": "Keep the chat window open.",
    "收到新消息后，回复建议会出现在这里。": "Reply suggestions will appear here when a new message arrives.",
    "保持聊天窗口打开。\n收到新消息后，回复建议会出现在这里。":
        "Keep the chat window open.\nReply suggestions will appear here when a new message arrives.",
    "AI 建议仅供参考，按你的语气调整后再发送。":
        "AI suggestions are for reference only; adjust them to your own voice before sending.",
    "对方最近说": "They just said",
    "对话前五轮": "Last 5 rounds",
    "判断与起草都会结合最近的对话前五轮（最多 10 条，含我和对方）。":
        "Judging and drafting both use the last 5 rounds (up to 10 messages, including both sides).",
    "话题 · ": "Topic · ",
    "续聊话题": "Follow-up ideas",
    "续聊备选 · 挑一条自然接下去": "Follow-up options · Pick one to keep chatting",
    "对方还没回复；不催促，顺着刚才的话题或相关近况轻松续聊。":
        "They haven't replied yet. Don't pressure them—continue lightly from the current topic or something related.",
    "暂未判断": "Not judged yet",
    "上次建议": "Previous suggestion",
    "回复来源：": "Reply source: ",
    "来源：": "Source: ",
    "思路 · ": "Approach · ",
    "恋爱宝典": "Love Handbook",
    "厚黑学 · 平级篇": "Thick Black Theory · Peer",
    "厚黑学 · 向上篇": "Thick Black Theory · Upward",
    "通用": "General",
    # Chat log
    "聊天记录": "Chat log",
    "展开聊天记录": "Show chat log",
    "收起聊天记录": "Hide chat log",
    "展开或收起聊天记录": "Show or hide chat log",
    "识别到的聊天内容会显示在这里": "Recognized chat messages appear here",
    # Settings — language
    "跟随系统": "Follow system",
    "简体中文": "简体中文",
    "English": "English",
    "回复语言": "Reply language",
    "中文": "Chinese",
    "三条候选回复使用的语言；只影响回复内容，不影响界面语言。":
        "Language for the three draft replies; affects reply content only, not the interface language.",
    "界面语言 / Language": "Interface language / Language",
    "选择后立即生效，并自动保存。": "Takes effect immediately and is saved automatically.",
    "语言已切换并保存。": "Language changed and saved.",
    "语言保存失败，请检查配置文件是否可写后重试。":
        "Could not save language. Check that the config file is writable and try again.",
    "本次选择立即生效；下次启动仍优先使用 JEVCHAT_LANG 指定的语言。":
        "Applies immediately; on next launch JEVCHAT_LANG still overrides the saved choice.",
    # Settings — relationship / style
    "你们的关系": "Your relationship",
    "例如：刚认识的朋友，正在慢慢熟悉": "e.g. New friends, slowly getting closer",
    "自定义关系背景": "Custom relationship",
    "说话风格（可选）": "Speaking style (optional)",
    "例如：话少、不用标点、偶尔用 doge、不说客套话":
        "e.g. Short replies, no punctuation, occasional emoji, no pleasantries",
    "说话风格": "Speaking style",
    "参考上下文": "Context messages",
    "参考的最近消息条数": "Number of recent messages to include",
    "开": "On",
    "关": "Off",
    "群聊指定回复对象": "Choose reply target in groups",
    "启动时检查更新": "Check for updates on startup",
    "调试视图": "Debug view",
    "回复偏好": "Reply preferences",
    "帮助助手把握称呼、语气和回应分寸。": "Helps the assistant get the tone and boundaries right.",
    "候选本来就照着你最近发的消息模仿；这里可以再补一句你自己的口吻。":
        "Drafts already mimic your recent messages; add a line here to describe your style.",
    "生成和判断时看最近这么多条消息。太少会丢上下文，太多会稀释重点，建议 6–12。":
        "How many recent messages judgment and drafting see. Too few loses context; too many dilutes focus. 6-12 recommended.",
    "开了以后群聊里可以选回复给谁，候选会针对 TA 写，填入时可带 @。关了就正常回复。":
        "When on, pick who to reply to in group chats; drafts target them and can prefix @Name. Off for normal replies.",
    "只向 GitHub 查最新版本号，不发送任何数据。国内访问 GitHub 慢的话关掉也行。":
        "Only asks GitHub for the latest version number; sends no data. Turn off if GitHub is slow.",
    "另开一个窗口实时显示截到的画面和识别框：绿 = 我、蓝 = 对方、灰 = 过滤掉的灰字、红 = 当成图片丢掉、黄 = 小字丢掉。只在内存里画，不存图。":
        "Opens another window showing captured frames and OCR boxes: green = me, blue = them, gray = filtered gray text, red = dropped as image, yellow = dropped as small text. Drawn in memory only; never saved.",
    # Settings — models
    "判断": "Judge",
    "起草": "Draft",
    "独立判断": "Independent judge",
    "判断 · Jev": "Judge · Jev",
    "起草 · 语言模型": "Draft · Language model",
    "判断方式": "Judging mode",
    "判断来源": "Judge source",
    "狗头军师 · 国内模型（默认）": "Goutou Junshi · Domestic model (default)",
    "Jev（原版保留）": "Jev (original, kept)",
    "Jev 原版 · OpenRouter（typesafe/jev-1.13）": "Jev original · OpenRouter (typesafe/jev-1.13)",
    "Jev 原版 · TypeSafe 直连（jev-latest）": "Jev original · TypeSafe direct (jev-latest)",
    "狗头军师判断：默认与起草用同一个国内模型；可打开下方开关单独选判断模型。":
        "Goutou Junshi judging: shares the domestic draft model by default; turn on the switch below to use a separate judge.",
    "Jev 原版判断 + 排序：需要填写 Jev 的密钥；起草仍用上面的模型。":
        "Original Jev judging + ranking: needs a Jev key; drafting still uses the model above.",
    "起草 · 语言模型（默认与判断同一个）": "Draft · Language model (shared with judging by default)",
    "默认判断和起草共用这一组来源、模型和密钥（推荐 DeepSeek 官网直连，国内快）。OpenAI / Anthropic / Gemini 三种协议走各自官方 SDK。":
        "Judging and drafting share this provider, model and key by default (DeepSeek direct recommended, fast in mainland China). OpenAI / Anthropic / Gemini use their official SDKs.",
    "判断使用独立模型": "Use a separate judge model",
    "关（默认）：狗头军师判断和起草用同一个模型、同一把密钥。开：可以为判断单独选来源、模型和 JUDGE_API_KEY。":
        "Off (default): Goutou Junshi and drafting share one model and one key. On: choose a separate provider, model and JUDGE_API_KEY for judging.",
    "判断 · 狗头军师（独立模型）": "Judge · Goutou Junshi (separate model)",
    "判断 · Jev（原版保留）": "Judge · Jev (original, kept)",
    "Jev 原版路线保留：7 道题 + best_reply 校准概率排序，需要 OpenRouter 或 TypeSafe 的 key；仅在判断来源选 Jev 时必填。":
        "Original Jev path kept: 7 questions + calibrated best_reply ranking; requires an OpenRouter or TypeSafe key, only when Judging mode is Jev.",
    "独立判断模型的 key（存为 JUDGE_API_KEY）；只在打开「判断使用独立模型」时使用。":
        "Key for the separate judge (stored as JUDGE_API_KEY); used only when 'Use a separate judge model' is on.",
    "上面选哪家就填哪家的 key；换来源重填一次，只存这一把。默认判断也共用它。":
        "Use the key for the selected provider; re-enter when switching. Only this key is stored. Shared with judging by default.",
    "起草时开启思考模式": "Enable thinking mode when drafting",
    "保存设置": "Save settings",
    "来源": "Source",
    "密钥": "API key",
    "模型": "Model",
    "获取模型": "Fetch models",
    "获取中…": "Fetching…",
    "已配置": "Configured",
    "未配置": "Not configured",
    "已配置，留空保留": "Configured; leave blank to keep",
    "输入 {name} API 密钥": "Enter the {name} API key",
    "共 {count} 个": "{count} models",
    "请先填写 {name} 的 API 密钥。": "Enter the {name} API key first.",
    "{name} 请先获取并选择一个模型。": "Fetch and choose a model for {name} first.",
    "获取失败，检查密钥、网络或 Base URL": "Fetch failed; check the API key, network, or Base URL",
    "这个来源没返回任何模型": "This provider returned no models",
    "设置已保存，将用于下一次回复。": "Settings saved. They apply to the next reply.",
    "判断意图、紧张度，并给三条候选排序。两家给的是同一个 Jev，必填。":
        "Judges intent and tension and ranks the three drafts. Both providers serve the same Jev; required.",
    "写那三条候选。OpenAI / Anthropic / Gemini 三种接口都走各自官方 SDK。默认 DeepSeek 官网直连，国内最快。":
        "Writes the three drafts. OpenAI / Anthropic / Gemini each use their official SDK. Defaults to DeepSeek direct, fastest in mainland China.",
    "保存后用于下一次生成的回复。": "Applies to the next generated reply after saving.",
    "OpenRouter 的 key 或 TypeSafe 的 key，看上面选的来源。":
        "Use the OpenRouter or TypeSafe key matching the source selected above.",
    "上面选哪家就填哪家的 key；换来源重填一次，只存这一把。":
        "Use the key for the selected provider; re-enter when switching. Only this one key is stored.",
    "关：秒回，够用。开：模型先想再写，更斟酌但慢好几倍、贵一些。只有 {providers} 认这个开关。":
        "Off: fast and sufficient. On: the model thinks before writing, more careful but several times slower and pricier. Only {providers} honor this switch.",
    "https://你的服务/v1": "https://your-service/v1",
    "自定义来源 Base URL": "Custom provider Base URL",
    "先填密钥": "Enter the API key first",
    "先填 Base URL": "Enter the Base URL first",
    "请填写关系背景，或选择一个已有选项。": "Enter the relationship or choose an existing option.",
    "自定义来源要填 Base URL。": "Custom providers need a Base URL.",
    "独立判断的自定义来源要填 Base URL。": "A custom independent judge needs a Base URL.",
    "先设置，再开始": "Set up first",
    "配置模型和关系背景，": "Configure models and relationship,",
    "让建议更贴近你们的对话。": "so suggestions fit your conversation.",
    "配置模型和关系背景，\n让建议更贴近你们的对话。":
        "Configure models and relationship\nto make suggestions fit your conversation.",
    "调整关系背景，配置判断和起草用的两个模型。":
        "Adjust relationship context and configure the judge and draft models.",
    # Status messages
    "设置已就绪，等待新消息": "Ready. Waiting for new messages",
    "采集已暂停": "Capture paused",
    "采集已暂停，聊天内容不再读取": "Capture paused; chat content is no longer read",
    "聊天内容暂时不再读取。": "Chat content is not being read right now.",
    "打开标题栏的开关，继续接收新消息。": "Turn the title-bar switch back on to resume.",
    "聊天内容暂时不再读取。\n打开标题栏的开关，继续接收新消息。":
        "Chat content is not being read right now.\nTurn the title-bar switch back on to resume.",
    "正在根据新消息整理回复…": "Drafting replies for the new message…",
    "暂时没有可用的回复": "No usable reply right now",
    "请按上方提示处理。收到新的对方消息后会再次尝试。":
        "Follow the prompt above. Will try again on their next message.",
    "建议已更新，选一句适合你的回复": "Suggestions updated. Pick the reply that fits.",
    "未生成可用回复，请等待下一条新消息。": "No usable reply generated. Wait for the next message.",
    "保存失败，请检查配置文件是否可写后重试。": "Save failed; check that the config file is writable and try again.",
    "未能填入，请确认聊天窗口可用后重试，或复制回复。":
        "Could not fill the input. Make sure the chat window is available, or copy the reply.",
    "已尝试填入，请确认内容后发送。": "Fill attempted. Check the text before sending.",
    "回复已复制，可粘贴并修改。": "Reply copied. Paste and edit as needed.",
    "等待新消息": "Waiting for new messages",
    "请先在设置中配置模型": "Configure a model in Settings first",
    "正在想一句合适的回复": "Finding the right reply",
    "正在结合上下文生成建议，稍等一下。": "Generating suggestions from the context. One moment.",
    "你已回复，等待对方的新消息": "You replied. Waiting for their next message",
    "未找到聊天窗口，打开后再开启采集": "Chat window not found; open it and start capture",
    "生成失败，请检查网络和服务设置；新消息到来后会重试。":
        "Generation failed. Check network and provider settings; will retry on a new message.",
    # Debug window
    "识别调试": "Recognition debug",
    "等待画面…": "Waiting for frames…",
    "开着采集，聊天窗口有动静就会有帧": "Capture is on; frames arrive when the chat window changes",
    "认不出消息区": "Cannot recognize the message area",
    "最近一帧 —— · 等待中…": "Latest frame — · waiting…",
    "最近一帧 {stamp} · 共 {count} 个框": "Latest frame {stamp} · {count} boxes",
    "会话：{title}": "Chat: {title}",
    "（未识别）": "(unrecognized)",
    "消息区：{area}": "Message area: {area}",
    "头部顶：y {top}": "Header top: y {top}",
    "OCR 耗时：{elapsed} ms": "OCR time: {elapsed} ms",
    "帧：{width}×{height}（原帧缩了 1/{scale} 再过队列）":
        "Frame: {width}×{height} (original downscaled 1/{scale} for the queue)",
    "框：{counts}": "Boxes: {counts}",
    "无": "None",
    "本帧 {count} 行": "{count} lines in this frame",
    "图例（蓝粗框 = 消息区，紫细框 = 头部会话名）":
        "Legend (thick blue = message area, thin purple = header chat name)",
    "绿": "Green",
    "蓝": "Blue",
    "灰": "Gray",
    "橙": "Orange",
    "红": "Red",
    "黄": "Yellow",
    "过滤掉的灰字": "filtered gray text",
    "当成发言人名": "treated as speaker name",
    "当成图片丢掉": "dropped as image",
    "小字丢掉": "dropped as small text",
    "去下载": "Download",
    # Relationship presets
    "恋人": "Romantic partner",
    "朋友": "Friend",
    "同事": "Colleague",
    "上级领导": "Boss / Supervisor",
    "家人": "Family",
    "自定义": "Custom",
    # Judgment labels (core/questions.py CHOICE_LABELS)
    "希望确认你在意": "Wants to feel you care",
    "表达不满或受伤": "Expressing hurt or anger",
    "希望你采取行动": "Wants you to take action",
    "希望了解原因": "Wants an explanation",
    "轻松交流": "Light conversation",
    "平和结束话题": "Closing the topic peacefully",
    "先核对聊天记录": "Check past messages first",
    "为已知问题道歉": "Apologize for a known fault",
    "给出具体承诺": "Give a concrete commitment",
    "说明事实与原因": "Explain facts and reasons",
    "回应并表达理解": "Acknowledge and show understanding",
    "简短回应或留白": "Keep it brief or leave space",
    "商量具体安排": "Work out concrete plans",
    "真诚道歉": "A sincere apology",
    "具体行动或安排": "Concrete action or plan",
    "清楚的解释": "A clear explanation",
    "关注与在意": "Attention and care",
    "可能无需补充回应": "Probably no further reply needed",
    # Misc fragments used in dynamic strings
    "备选": "Alternative",
    "填入时带 @": "Include @ when filling",
    "展开": "Expand",
    "收起": "Collapse",
    "我": "Me",
    "对方": "Them",
    "建议：": "Suggested action: ",
    "可能意图 · ": "Likely intent · ",
    "可能需要 · ": "They may need · ",
    "紧张度": "Tension",
    "紧张度待判断": "Tension pending",
    "需要配置模型": "Model setup required",
    "仅填入输入框 · 发送由你确认": "Fills the input only · You press Send",
    "有新版本 v": "New version v",
    "有新版本 v{version}": "New version v{version}",
    "更新": "updated",
    "共 ": "Total ",
    " 来源": " Source",
    " API 密钥": " API key",
    " 模型": " Model",
    "获取": "Fetch",
    "的可用模型列表": " available models",
    "按「": "Regenerating for '",
    "」重新生成…": "'…",
    "按「{name}」重新生成…": "Regenerating for '{name}'…",
    "未找到聊天窗口，请确认已经打开": "Chat window not found; make sure it is open",
    "输入区域尚不可用，请确认聊天窗口可见（不要最小化）":
        "Input area unavailable; make sure the chat window is visible (not minimized)",
    "分析失败: ": "Analysis failed: ",
    "起草来源 ": "Draft provider ",
    " 没填密钥，去设置里补上": " has no API key; add it in settings",
}

TABLES = {"en": EN, "zh": {}}


def _lang() -> str:
    env = (os.environ.get("JEVCHAT_LANG") or "").strip().lower()
    return _resolve(env if env else selected_language())


_LANG = _lang()
_TABLE = TABLES.get(_LANG, {})


def T(text: str) -> str:
    """界面文案：查得到就翻译，查不到原样返回。"""
    return _TABLE.get(text, text)


def language() -> str:
    """当前进程正在显示的实际语言：zh 或 en。"""
    return _LANG


def reload(lang: str | None = None) -> None:
    """显式选择立即覆盖当前语言；省略参数则重新读取启动配置。"""
    global _LANG, _TABLE
    _LANG = _lang() if lang is None else _resolve(lang)
    _TABLE = TABLES.get(_LANG, {})


def bind(widget, source, setter="setText"):
    """保留中文 key 或动态文案函数，在语言变化时重放指定的 setter。"""
    bindings = getattr(widget, "_i18n_bindings", None)
    if bindings is None:
        bindings = widget._i18n_bindings = {}
    bindings[setter] = source
    getattr(widget, setter)(source() if callable(source) else T(source))
    return widget


def retranslate(root) -> None:
    """只刷新显式绑定的界面文案，避免把聊天内容或用户输入当成翻译键。"""
    from PySide6.QtCore import QObject

    for widget in [root, *root.findChildren(QObject)]:
        for setter, source in getattr(widget, "_i18n_bindings", {}).items():
            getattr(widget, setter)(source() if callable(source) else T(source))


if __name__ == "__main__":  # 自测
    assert selected_language() in ("system", "zh", "en")
    assert _resolve("zh") == "zh" and _resolve("en") == "en"
    assert _resolve("system") in ("zh", "en")
    _TABLE = EN
    assert T("设置") == "Settings" and T("没有这条") == "没有这条"
    missing = [k for k, v in EN.items() if not str(v).strip()]
    assert not missing, missing
    print(f"i18n ok · en {len(EN)} strings · languages {[c for _, c in LANGUAGES]}")
