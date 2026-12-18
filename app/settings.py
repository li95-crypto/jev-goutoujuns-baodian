# -*- coding: utf-8 -*-
"""设置持久化。key 硬约束（docs/KICKOFF.md #6）：只进环境变量，绝不落文件；其余设置落 config.json。

key 的持久化走 Windows 用户环境变量（注册表 HKCU\\Environment，跟 setx 写的是同一个地方）。
全程只有两把：判断 JEV_API_KEY、起草 LLM_API_KEY，跟选哪家来源无关。
读的时候先看进程环境，没有就直接读注册表——IDE 启动时把环境快照拿走了，之后再 Run 继承的还是旧环境，
只靠 os.environ 会「保存了下次打开还是没有」。"""
from __future__ import annotations

import ctypes
import json
import os
import sys  # 只为下面这一处：打包后 __file__ 指向临时解包目录，config.json 得放在 exe 旁边才存得住

from core.providers import CUSTOM, DRAFT_PROVIDERS, JEV_ENV, JEV_PROVIDERS, JUDGE_ENV, LEGACY, LLM_ENV

_ROOT = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
         else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_CONFIG = os.path.join(_ROOT, "config.json")
_DEFAULT_RELATIONSHIP = "romantic partners"
_DEFAULT_CONTEXT = 10
_DEFAULT_JEV = "openrouter"
_DEFAULT_DRAFT = "deepseek"
_DEFAULT_JUDGE_ENGINE = "doghead"  # V1.0：默认用国内模型的狗头军师判断；Jev 仍可选
_DEFAULT_GITHUB_REPO = "GITHUB_REPO_URL"  # 占位符：打开检查更新前必须换成真实 GitHub 仓库地址
_DEFAULT_DISTILL_PERIOD = "day"


def _read(name: str, default=None):
    """读 config.json 里的一个字段；每次都重新读文件，改设置不用重启进程。"""
    try:
        with open(_CONFIG, encoding="utf-8") as f:
            value = json.load(f).get(name)
    except (OSError, ValueError):
        return default
    return default if value is None else value

def relationship() -> str:
    return str(_read("relationship") or _DEFAULT_RELATIONSHIP)

def context() -> int:
    """参考上下文条数：起草和判断各看最近多少条消息。3~30，缺失/脏数据一律退默认值。"""
    try:
        n = int(_read("context", _DEFAULT_CONTEXT))
    except (TypeError, ValueError):
        return _DEFAULT_CONTEXT
    return max(3, min(30, n))

def style() -> str:
    """用户自己描述的说话风格（可选，自由文本），只喂给起草模型。默认空 = 只照着最近的消息模仿。"""
    return str(_read("style") or "")

def language() -> str:
    """配置中选择的界面语言选项：system / zh / en；缺失或旧值按默认 zh。"""
    value = str(_read("lang") or "zh").strip().lower()
    return value if value in ("system", "zh", "en") else "zh"

def reply_language() -> str:
    """设置里的回复语言：zh（中文，默认）/ en（English）；与界面语言相互独立。"""
    value = str(_read("reply_language") or "zh").strip().lower()
    return value if value in ("zh", "en") else "zh"

def jev_provider() -> str:
    """判断模型走哪家：openrouter（默认）或 typesafe 直连。"""
    v = _read("jev_provider")
    return v if v in JEV_PROVIDERS else _DEFAULT_JEV

def jev_model() -> str:
    """判断模型 id；空 = 用该来源的默认模型。"""
    return str(_read("jev_model") or "") or JEV_PROVIDERS[jev_provider()].default

def draft_provider() -> str:
    """起草走哪家（见 core/providers.DRAFT_PROVIDERS）。老配置里的 openrouter/deepseek 照样认。"""
    v = _read("draft_provider")
    return v if v in DRAFT_PROVIDERS else _DEFAULT_DRAFT

def draft_provider_name() -> str:
    return DRAFT_PROVIDERS[draft_provider()].name

def draft_model() -> str:
    """起草模型 id；空 = 用该来源的默认模型（有的来源没有默认，那就得自己选）。"""
    return str(_read("draft_model") or "") or DRAFT_PROVIDERS[draft_provider()].default

def draft_base_url() -> str:
    """自定义来源的 Base URL；其余来源用表里的，这里返回空。"""
    return str(_read("draft_base_url") or "") if draft_provider() in CUSTOM else ""

def reply_target() -> bool:
    """群聊指定回复对象：开了才在界面上选回复给谁、才把对象喂给模型。默认关。"""
    return bool(_read("reply_target", False))

def thinking() -> bool:
    """起草时是否开思考模式：慢且贵，默认关。只有 DeepSeek / OpenRouter / Anthropic / Gemini 吃它。"""
    return bool(_read("thinking", False))

def check_update() -> bool:
    """启动时要不要去 GitHub 查一次最新版本号：默认关（V1.0.1 起），要开还得先填 GitHub 地址库。"""
    return bool(_read("check_update", False))

def github_repo() -> str:
    """GitHub 地址库（仓库地址），检查更新从它解析 releases；默认占位符，必须换成真实地址。"""
    return str(_read("github_repo") or _DEFAULT_GITHUB_REPO).strip()

def chatlog_enabled() -> bool:
    """本地对话记录 + 周期蒸馏总结：默认关，打开才记录自己说的话并在启动后台整理。"""
    return bool(_read("chatlog_enabled", False))

def distill_period() -> str:
    """蒸馏周期：day=每天 / week=每周 / month=每月；每次启动后后台整理当前周期。"""
    value = str(_read("distill_period") or _DEFAULT_DISTILL_PERIOD).strip().lower()
    return value if value in ("day", "week", "month") else _DEFAULT_DISTILL_PERIOD

def capture_profile() -> str:
    """采集对象档案 key（app/profiles）；默认微信。"""
    return str(_read("capture_profile") or "wechat").strip()

def debug_view() -> bool:
    """调试视图：另开一个窗口实时画识别框。默认关，开了子进程才往队列里送帧。"""
    return bool(_read("debug_view", False))

# ---------- V1.0：判断引擎 / 默认与起草同模型 / 可分开自定义 ----------

def judge_engine() -> str:
    """doghead = 狗头军师判断（国内模型，默认）；jev = 原版 Jev 判断 + 排序。"""
    value = str(_read("judge_engine") or _DEFAULT_JUDGE_ENGINE).strip().lower()
    return value if value in ("doghead", "jev") else _DEFAULT_JUDGE_ENGINE

def judge_same_model() -> bool:
    """默认 True：判断和起草共用起草那组的来源/模型/密钥；False 才用独立的 judge_*。"""
    return bool(_read("judge_same_model", True))

def judge_provider_raw() -> str:
    value = _read("judge_provider")
    return value if value in DRAFT_PROVIDERS else draft_provider()

def judge_model_raw() -> str:
    return str(_read("judge_model") or "") or DRAFT_PROVIDERS[judge_provider_raw()].default

def judge_base_url_raw() -> str:
    return str(_read("judge_base_url") or "") if judge_provider_raw() in CUSTOM else ""

def judge_provider() -> str:
    """实际生效的判断来源：默认跟随起草；单独选时才读 judge_provider。"""
    return draft_provider() if judge_same_model() else judge_provider_raw()

def judge_model() -> str:
    return draft_model() if judge_same_model() else judge_model_raw()

def judge_base_url() -> str:
    return draft_base_url() if judge_same_model() else judge_base_url_raw()

def _read_env(env_name: str) -> str:
    """进程环境优先；没有就读注册表并带进进程环境，之后 core/ 里按 os.environ 读就有了。"""
    v = os.environ.get(env_name, "").strip()
    if not v:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = str(winreg.QueryValueEx(k, env_name)[0]).strip()
        except Exception:  # 非 Windows / 没这个值
            v = ""
        if v:
            os.environ[env_name] = v
    return v

def _get_key(env_name: str) -> str:
    """key 槽之一。新名字空着就退回老版本按来源存的变量（下次保存会抄进新名字）。"""
    return _read_env(env_name) or _read_env(LEGACY.get(env_name, ""))

def _set_key(env_name: str, value: str) -> None:
    """只写进程环境 + HKCU\\Environment，不写任何文件。"""
    os.environ[env_name] = value
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, env_name, 0, winreg.REG_SZ, value)
    except Exception:
        pass  # 非 Windows（本机 Mac 开发）走不到，忽略


def _notify_env() -> None:
    """告诉别的进程环境变量变了。不能用 SendMessageTimeout 对 HWND_BROADCAST：
    它会逐个窗口等回复，超时 5 秒还按窗口数累加，保存按钮在界面线程上就卡死。
    SendNotifyMessage 把消息交出去就返回。"""
    try:
        fn = ctypes.windll.user32.SendNotifyMessageW
        fn.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p)
        fn.restype = ctypes.c_int
        fn(0xFFFF, 0x001A, 0, "Environment")  # HWND_BROADCAST, WM_SETTINGCHANGE
    except Exception:
        pass

def jev_key() -> str:
    """判断那把 key，两家来源共用。"""
    return _get_key(JEV_ENV)

def has_jev_key() -> bool:
    return bool(jev_key())

def llm_key() -> str:
    """起草那把 key，所有语言模型来源共用。"""
    return _get_key(LLM_ENV)

def has_llm_key() -> bool:
    if draft_provider() == "workbuddy":
        try:
            from core.workbuddy_bridge import available
            return bool(available())
        except Exception:
            return False
    return bool(llm_key())

def judge_key_raw() -> str:
    """独立判断模型那把 key（只在「判断使用独立模型」时用）。"""
    return _get_key(JUDGE_ENV)

def judge_key() -> str:
    """实际判断要用的 key：默认同一个模型 = 起草那把；独立模型才用 JUDGE_API_KEY。"""
    return llm_key() if judge_same_model() else judge_key_raw()

def has_judge_config() -> bool:
    if judge_engine() == "jev":
        return has_jev_key()
    if judge_provider() == "workbuddy":
        try:
            from core.workbuddy_bridge import available
            return bool(judge_model()) and bool(available())
        except Exception:
            return False
    return bool(judge_model()) and bool(judge_key())

def has_key() -> bool:
    """界面上的「配好了没有」：起草必须可用；狗头军师判断默认复用起草，Jev 模式还要 Jev key。"""
    return has_llm_key() and has_judge_config()

def save(relationship_text: str | None = None, context_n: int | None = None, *,
         jev_provider_text: str | None = None, jev_key_text: str | None = None,
         jev_model_text: str | None = None, draft_provider_text: str | None = None,
         llm_key_text: str | None = None, draft_model_text: str | None = None,
         draft_base_url_text: str | None = None, reply_target_on: bool | None = None,
         style_text: str | None = None, thinking_on: bool | None = None,
         check_update_on: bool | None = None, debug_view_on: bool | None = None,
         lang_text: str | None = None, judge_engine_text: str | None = None,
         judge_same_model_on: bool | None = None, judge_provider_text: str | None = None,
          judge_key_text: str | None = None, judge_model_text: str | None = None,
          judge_base_url_text: str | None = None, reply_language_text: str | None = None,
          github_repo_text: str | None = None, chatlog_on: bool | None = None,
          distill_period_text: str | None = None, capture_profile_text: str | None = None) -> None:
    """每个参数为空/None = 保留当前值。key 只写进程环境 + HKCU\\Environment，不写任何文件。"""
    jev = jev_provider_text if jev_provider_text in JEV_PROVIDERS else jev_provider()
    draft = draft_provider_text if draft_provider_text in DRAFT_PROVIDERS else draft_provider()
    engine = judge_engine_text if judge_engine_text in ("doghead", "jev") else judge_engine()
    same = judge_same_model() if judge_same_model_on is None else bool(judge_same_model_on)
    jprovider = judge_provider_text if judge_provider_text in DRAFT_PROVIDERS else judge_provider_raw()
    # 没重填就把老变量里的值抄进新名字，迁移一次性做完（_get_key 已经退回读过老的了）
    wrote_key = False
    for env, typed in ((JEV_ENV, jev_key_text), (LLM_ENV, llm_key_text)):
        value = typed or ("" if _read_env(env) else _get_key(env))
        if value:
            _set_key(env, value)
            wrote_key = True
    if judge_key_text:
        _set_key(JUDGE_ENV, judge_key_text.strip())
        wrote_key = True
    if wrote_key:
        _notify_env()
    n = context() if context_n is None else max(3, min(30, int(context_n)))
    # 空串 = 清掉，None = 原样留着（读原始字段，别读补过默认值的那个）
    keep = lambda new, name: str(_read(name) or "") if new is None else str(new).strip()
    flag = lambda new, now: now() if new is None else bool(new)
    # 整个 dict 必须在 open(..., "w") **之前**拼好：open 一上来就把文件截断，
    # 之后再 _read() 读到的是空文件，None 那几项就不是「保留」而是被清空了。
    data = {
        # 关系为空 = 只改别的开关（调试视图那种单项保存），别把它写没了
        "relationship": relationship_text or relationship(), "context": n,
        "style": keep(style_text, "style"),
        "judge_engine": engine, "judge_same_model": same,
        "judge_provider": jprovider, "judge_model": keep(judge_model_text, "judge_model"),
        "judge_base_url": keep(judge_base_url_text, "judge_base_url"),
        "jev_provider": jev, "jev_model": keep(jev_model_text, "jev_model"),
        "draft_provider": draft, "draft_model": keep(draft_model_text, "draft_model"),
        "draft_base_url": keep(draft_base_url_text, "draft_base_url"),
        "reply_target": flag(reply_target_on, reply_target),
        "thinking": flag(thinking_on, thinking),
        "check_update": flag(check_update_on, check_update),
        "github_repo": keep(github_repo_text, "github_repo") or _DEFAULT_GITHUB_REPO,
        "chatlog_enabled": flag(chatlog_on, chatlog_enabled),
        "distill_period": (distill_period_text if distill_period_text in ("day", "week", "month")
                           else distill_period()),
        "capture_profile": keep(capture_profile_text, "capture_profile") or "wechat",
        "debug_view": flag(debug_view_on, debug_view),
    }
    lang = _read("lang") if lang_text is None else lang_text.strip().lower()
    if lang is not None:
        data["lang"] = lang
    reply_lang = reply_language() if reply_language_text is None else (
        reply_language_text if reply_language_text in ("zh", "en") else reply_language())
    data["reply_language"] = reply_lang
    with open(_CONFIG, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
