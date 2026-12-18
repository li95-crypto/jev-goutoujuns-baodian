# -*- coding: utf-8 -*-
"""父进程：只管界面。截图 + OCR 在 app/worker.py 的子进程里跑，队列里收新消息 →
冒出新的对方消息才调 engine → 悬浮窗给 3 条候选 → 人点「填入」。发送永远手动。静默期零调用。
上下文、结果、聊天记录都按会话名（子进程 OCR 头部标题得来）分开存，切会话不串味。

    pip install rapidocr-onnxruntime numpy windows-capture PySide6-Fluent-Widgets
两个模型（判断 Jev / 起草语言模型）的来源和 key 在独立设置页填写，不用改代码。IDE 里直接 Run。
"""
import ctypes
import multiprocessing
import queue
import threading
import traceback
from collections import deque

from app import settings, update, worker, profiles
from app.capture import find_chat_hwnd
from app.fill import fill
from app.overlay import Overlay
from app.version import VERSION
from core.engine import analyze, analyze_followup
from core import chatlog
from core.memory import MemoryStore, dated_now
from app.i18n import T

# {会话名: {history, result, rev, target, senders}}：每个会话各自的上下文、上次结果和版本号，互不串味
# history 里是 [(who, text, name)]，engine 只认 her/me，name 是群里的发言人（单聊/自己说的是 None）；
# 只是缓冲区，实际喂模型几条由设置里的「参考上下文」决定
# senders：这个群里发过言的人，去重、最近的排最前；target：用户挑的回复对象（None = 跟着最近那个走）
chats = {}
state = {"area": None, "busy": False, "rerun": None, "hwnd": None, "chat": "", "just_switched": None,
         "threads": [], "shutdown": False}
results = queue.Queue()
update_result = queue.Queue()  # 独立小队列，别跟 results 的 (kind, r, title, revision) 形状搅在一起
memory_store = MemoryStore()  # 每会话一份本地记忆文档：memory/chats/<会话>.json


def chat_of(title):
    return chats.setdefault(title, {"history": deque(maxlen=60), "timed": deque(maxlen=60),
                                    "memory_done": set(), "result": None,
                                    "followup_result": None, "followup_rev": None, "rev": 0,
                                    "target": None, "senders": []})


def target_of(title):
    """这个会话现在的回复对象：用户挑过且人还在就用它，否则用最近说话的那个；单聊没有发言人 → None。"""
    chat = chat_of(title)
    if chat["target"] in chat["senders"]:
        return chat["target"]
    return chat["senders"][0] if chat["senders"] else None


def fill_reply(text):
    if state["hwnd"] is None:  # 子进程重开过，hwnd 可能换了，用最新的
        raise RuntimeError(T("未找到聊天窗口，请确认已经打开"))
    if state["area"] is None:
        raise RuntimeError(T("输入区域尚不可用，请确认聊天窗口可见（不要最小化）"))
    if settings.reply_target() and ov.at_prefix_enabled():
        target = target_of(ov.current_chat())  # 填进去的是界面上正看着的那个会话的对象
        if target:
            text = f"@{target} " + text  # 纯文本，微信不认成真正的 @，只是让群里看得出在跟谁说
    fill(state["hwnd"], state["area"], text)


def spawn_worker():
    """开一个采集子进程，它跟着 capture_on 走：置位=采集，清掉=暂停。"""
    p = multiprocessing.Process(target=worker.run,
                                args=(q, state["hwnd"], capture_on, debug_on, state.get("app")),
                                daemon=True)
    p.start()
    return p


def set_debug(on):
    """调试视图开关：开 → 开窗 + 置位（子进程这才开始送帧，一帧 2~3MB）；关 → 清掉 + 收窗。"""
    global dbg
    if not on:
        debug_on.clear()
        if dbg is not None:
            dbg.hide()
        return
    if dbg is None:
        from app.debugwin import DebugWindow

        dbg = DebugWindow(on_close=on_debug_closed)
    dbg.show()
    debug_on.set()


def on_debug_closed():
    """用户直接关了调试窗 = 把开关也关了，否则设置页显示开着但没窗。"""
    debug_on.clear()
    ov.set_debug_switch(False)
    settings.save(debug_view_on=False)


def on_language_changed():
    """主界面切换语言后，同步刷新已经打开过的调试窗。"""
    if dbg is not None:
        dbg.retranslate()


def on_toggle_capture(on):
    """标题栏开关。启动时没找到微信就没有子进程，这会儿再找一次，找到了才真开得起来。"""
    global child
    if not on:
        capture_on.clear()
        # 关闭采集 = 收起这个会话：历史、候选、对话显示一起清掉，下次打开从干净状态开始
        title = ov.current_chat()
        if title:
            chat = chat_of(title)
            chat.update({"history": deque(maxlen=60), "timed": deque(maxlen=60),
                         "memory_done": set(), "result": None,
                         "followup_result": None, "followup_rev": None, "rev": 0,
                         "target": None, "senders": []})
            state["rerun"] = None
            state["busy"] = False
            ov.set_busy(False)
            ov.clear_chat(title)
            ov.set_status("采集已关闭，当前会话内容已清空", "idle")
        return
    if child is None:
        try:
            state["hwnd"], found = find_chat_hwnd(settings.capture_profile())
            state["app"] = found.key
        except RuntimeError:
            ov.set_capture(False, "未找到采集对象窗口，请先打开它（或到设置「标记新对象」）")
            return
        child = spawn_worker()
    capture_on.set()


def on_capture_target(key):
    """设置页/标题栏切换采集对象：停旧采集子进程、清当前会话、按新档案找窗口重开。"""
    global child
    was_on = capture_on.is_set()
    # 停旧采集
    capture_on.clear()
    if child is not None:
        child.terminate()
        child.join(timeout=2)
        child = None
    state["area"] = None
    state["busy"] = False
    ov.set_busy(False)
    # 清当前会话缓存
    title = ov.current_chat()
    if title:
        chat = chat_of(title)
        chat.update({"history": deque(maxlen=60), "timed": deque(maxlen=60),
                     "memory_done": set(), "result": None,
                     "followup_result": None, "followup_rev": None, "rev": 0,
                     "target": None, "senders": []})
        state["rerun"] = None
        ov.clear_chat(title)
    # 按新档案通知界面：网页版只复制
    data = profiles.load(key) or {}
    ov.set_capture_fill_enabled(bool(data.get("fill_enabled", True)))
    # 找新窗口
    try:
        state["hwnd"], found = find_chat_hwnd(key)
        state["app"] = found.key
    except RuntimeError:
        ov.set_capture(False, "未找到「%s」的窗口，请先打开它" % (data.get("name") or key))
        return
    if was_on:  # 之前在采集 → 用新对象重开
        child = spawn_worker()
        capture_on.set()
        ov.set_capture(True)
        ov.set_status("已切换到「%s」" % (data.get("name") or key), "success")
    else:
        ov.set_capture(False, "已切换到「%s」，点标题栏开关开始" % (data.get("name") or key))


def analyze_bg(msgs, title, revision, reply_to=None, mode="reply"):
    """后台线程只跑网络调用，结果丢队列；UI 只在主线程的 tick 里动（Qt 不能跨线程碰）。"""
    try:
        memory_text = memory_store.format_for_prompt(title)
        if mode == "followup":
            r = analyze_followup(msgs, settings.relationship(), context=settings.context(),
                                 model=settings.draft_model() or None,
                                 provider=settings.draft_provider(),
                                 base_url=settings.draft_base_url() or None,
                                 style=settings.style(), thinking=settings.thinking(),
                                 judge_provider=settings.judge_provider(),
                                 judge_model=settings.judge_model() or None,
                                 judge_base_url=settings.judge_base_url() or None,
                                 judge_key=settings.judge_key(),
                                 reply_language=settings.reply_language(),
                                 memory_text=memory_text)
        else:
            r = analyze(msgs, settings.relationship(), context=settings.context(),
                                   model=settings.draft_model() or None,
                                   provider=settings.draft_provider(),
                                   base_url=settings.draft_base_url() or None,
                                   reply_to=reply_to, style=settings.style(),
                                   thinking=settings.thinking(),
                                   jev_provider=settings.jev_provider(),
                                   jev_model=settings.jev_model() or None,
                                   judge_engine=settings.judge_engine(),
                                   judge_provider=settings.judge_provider(),
                                   judge_model=settings.judge_model() or None,
                                   judge_base_url=settings.judge_base_url() or None,
                                   judge_key=settings.judge_key()
                                   if settings.judge_engine() == "doghead" else "",
                                   reply_language=settings.reply_language(),
                                   memory_text=memory_text)
        results.put(("ok", r, title, revision, mode))
    except Exception as e:
        results.put(("err", f"{T('分析失败: ')}{e}", title, revision, mode))


def remember_bg(title, batch):
    """后台判断新消息是否值得存入长期记忆；不阻塞聊天，提取失败会退回本地规则。"""
    try:
        provider = settings.draft_provider()
        key = "" if provider == "workbuddy" else settings.llm_key()
        memory_store.remember(
            title, batch, provider=provider, model=settings.draft_model() or None,
            base_url=settings.draft_base_url() or None, api_key=key, timeout=60,
        )
    except Exception:
        pass


def queue_memory(title, chat, timed_new):
    """把新消息（含较早的约定/偏好）交给后台记忆判断；每条只判断一次。"""
    pending = []
    for item in timed_new:
        key = (item[0], item[1], item[3])
        if key in chat["memory_done"]:
            continue
        chat["memory_done"].add(key)
        pending.append(item)
    if pending:
        spawn_bg(remember_bg, (title, pending))


def spawn_bg(fn, args):
    """后台任务统一登记：退出时能收尾，在线版不调本地推理优先级。"""
    def wrapped():
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()
        finally:
            try:
                state["threads"].remove(threading.current_thread())
            except Exception:
                pass
    t = threading.Thread(target=wrapped, daemon=True)
    state["threads"].append(t)
    t.start()
    return t


def check_update_bg():
    """启动时后台查一次新版本：网络调用在线程里，仓库地址取设置里的 GitHub 地址库。"""
    r = update.check_latest(VERSION, settings.github_repo())
    if r:
        update_result.put(r)


def distill_bg():
    """启动后后台蒸馏一次：把本周期我发出的消息用起草模型整理成精炼总结，只存本地。"""
    try:
        period = settings.distill_period()
        if chatlog.has_summary(period):
            return
        provider = settings.draft_provider()
        key = "" if provider == "workbuddy" else settings.llm_key()

        def _chat(system, user_text):
            from core import llm as _llm
            from core.providers import DRAFT_PROVIDERS
            spec = DRAFT_PROVIDERS[provider]
            return _llm.chat(spec.protocol, settings.draft_base_url() or spec.base or None,
                             key, settings.draft_model() or spec.default, system,
                             [("user", user_text)])

        chatlog.distill(period, _chat, settings.draft_model() or "")
    except Exception:
        pass  # 蒸馏失败绝不影响主流程；下次启动重试


def start_analyze(title, msgs):
    if not settings.has_judge_config():
        ov.set_status("请先在设置中配置模型", "warning")
        return
    if not settings.has_llm_key():
        ov.set_status(lambda name=settings.draft_provider_name():
                      f"{T('起草来源 ')}{name}{T(' 没填密钥，去设置里补上')}", "warning")
        return
    state["busy"] = True
    ov.set_busy(True)
    reply_to = target_of(title) if settings.reply_target() else None  # 开关关着就是今天的行为
    spawn_bg(analyze_bg, (msgs, title, chat_of(title)["rev"], reply_to))


def start_followup(title, msgs):
    """最后一条是我：判断模型识别话题 → 起草按会话内容找一个相关切入点，生成续聊候选。"""
    if not settings.has_judge_config():
        ov.set_status("请先在设置中配置模型", "warning")
        return False
    if not settings.has_llm_key():
        ov.set_status(lambda name=settings.draft_provider_name():
                      f"{T('起草来源 ')}{name}{T(' 没填密钥，去设置里补上')}", "warning")
        return False
    state["busy"] = True
    ov.set_busy(True)
    if title == ov.current_chat():
        ov.set_status("对方还没回复，正在根据会话内容找续聊话题…", "busy")
    spawn_bg(analyze_bg, (msgs, title, chat_of(title)["rev"], None, "followup"))
    return True


def maybe_followup(title, force=False):
    """打开/切到某会话时，若最后一条是我且对方没回，则给续聊备选；同一状态缓存复用，不重复调用模型。"""
    chat = chat_of(title)
    msgs = list(chat["history"])
    if not msgs or msgs[-1][0] != "me":
        return False
    if not any(m[0] == "her" for m in msgs):
        return False
    cached = chat.get("followup_result")
    if not force and cached and chat.get("followup_rev") == chat["rev"]:
        chat["result"] = cached
        if title == ov.current_chat():
            ov.show(cached)
        return True
    chat["result"] = None
    chat["followup_result"] = None
    chat["followup_rev"] = None
    if title == ov.current_chat():
        ov.show_cached(None)
    if state["busy"]:
        state["rerun"] = (title, msgs, "followup")
        ov.set_busy(True)
        if title == ov.current_chat():
            ov.set_status("对方还没回复，正在根据会话内容找续聊话题…", "busy")
        return True
    return start_followup(title, msgs)


def on_target_change(title, name):
    """用户挑了回复对象：记下来，这个会话里有对方的话就照新对象重跑一次。"""
    chat = chat_of(title)
    chat["target"] = name
    msgs = list(chat["history"])
    if not any(m[0] == "her" for m in msgs):
        return
    if state["busy"]:
        state["rerun"] = (title, msgs)
        ov.set_busy(True)
    else:
        start_analyze(title, msgs)


def on_relationship_change(old_relationship=None, new_relationship=None):
    """用户把关系从朋友切到恋人等：当前会话按新关系重新判断/选择回复包/起草，无需等新消息。"""
    title = ov.current_chat()
    if not title:
        return
    chat = chat_of(title)
    msgs = list(chat["history"])
    chat["result"] = None  # 旧关系生成的候选不能留着冒充新关系的结果
    chat["followup_result"] = None
    chat["followup_rev"] = None
    if not any(m[0] == "her" for m in msgs):
        ov.set_status("关系已更新；等对方发来消息后按新关系生成", "idle")
        return
    chat["rev"] += 1
    last_is_me = msgs[-1][0] == "me"
    if last_is_me:
        # 最后一条是我：按新关系重新生成续聊备选（仍贴合当前话题、不催回）
        if state["busy"]:
            state["rerun"] = (title, msgs, "followup")
            ov.set_busy(True)
            ov.set_status("正在按新关系重新生成续聊话题…", "busy")
        else:
            start_followup(title, msgs)
            if state["busy"]:
                ov.set_status("正在按新关系重新生成续聊话题…", "busy")
        return
    if state["busy"]:
        state["rerun"] = (title, msgs)
        ov.set_busy(True)
        ov.set_status("正在按新关系重新生成回复…", "busy")
    else:
        start_analyze(title, msgs)
        if state["busy"]:
            ov.set_status("正在按新关系重新生成回复…", "busy")


def drain():
    """把子进程队列里攒的东西全收掉。"""
    global child
    while True:
        try:
            msg = q.get_nowait()
        except queue.Empty:
            return
        kind = msg[0]
        if kind == "area":  # 只是窗口挪了位置，坐标跟着更新，别的什么都不用动
            state["area"] = msg[1]
            continue
        if kind == "chat":  # 微信切了会话，界面跟过去（用户正浏览别的会话时也跟，微信是准的）
            title = msg[1]
            state["chat"] = title
            ov.set_chat(title)
            chat = chat_of(title)
            if chat["history"]:
                # 已认识的会话：直接按最后一条判断要不要给续聊备选；最后是对方时保持原行为
                state["just_switched"] = None
                maybe_followup(title)
            else:
                # 第一次见/还没消息：等紧接着的 lines 事件装好历史后再判断（只在这轮“刚打开”生效）
                state["just_switched"] = title
            continue
        if kind == "debug":  # 调试视图的一帧；窗口不在就直接丢掉
            if dbg is not None:
                dbg.show_packet(msg[1])
            continue
        if kind == "status":  # 单帧识别失败/报错，提示一下就好，别把正在跑的分析和已知坐标清掉
            ov.set_status(msg[1], "warning")
            ov.log(msg[1])
            continue
        if kind == "paused":  # 子进程确认已暂停
            ov.set_capture(False)
            continue
        if kind == "resumed":  # 子进程重新开始采集
            ov.set_capture(True)
            continue
        if kind == "dead":  # 采集彻底停了（微信关了之类），这才是真的要清状态
            state["area"] = None
            for c in chats.values():  # 在跑的分析作废，回来的结果不再往界面上贴
                c["rev"] += 1
            state["rerun"] = None
            ov.invalidate_replies()
            ov.set_busy(False)
            ov.set_capture(False, msg[1])
            ov.log(msg[1])
            if child is not None:  # 子进程已经不干活了，收掉引用，下次打开开关重开一个
                child.terminate()
                child.join()
                child = None
            continue
        _, title, new, area = msg
        state["area"] = area
        chat = chat_of(title)
        chat["rev"] += 1  # 这个会话有新消息了，它在跑的分析作废
        just_opened = state.get("just_switched") == title
        if just_opened:
            state["just_switched"] = None
        if title == ov.current_chat():  # 看的是别的会话就别把人家的候选划掉
            ov.invalidate_replies()
        stamp = dated_now()
        timed_new = []
        for who, name, text in new:
            chat["history"].append((who, text, name))
            timed = (who, text, name, stamp)
            chat["timed"].append(timed)
            timed_new.append(timed)
            ov.log_message(who, text, name, chat=title)
            if who == "me" and settings.chatlog_enabled():
                chatlog.record_mine(title, text)
            if who == "her" and name:  # 群里发过言的人，去重后最近的排最前
                if name in chat["senders"]:
                    chat["senders"].remove(name)
                chat["senders"].insert(0, name)
        queue_memory(title, chat, timed_new)  # 先记：承诺/约定/偏好即便之后滑出五轮窗口也不会丢
        ov.set_targets(title, chat["senders"], target_of(title))  # 显不显示这一行由悬浮窗按开关决定
        if new[-1][0] == "her":  # 只有对方最新说话才值得分析
            chat["followup_result"] = None
            chat["followup_rev"] = None
            msgs = list(chat["history"])
            if state["busy"]:
                state["rerun"] = (title, msgs)
                ov.set_busy(True)
            else:
                start_analyze(title, msgs)
        else:
            chat["result"] = None
            chat["followup_result"] = None
            chat["followup_rev"] = None
            state["rerun"] = None
            ov.set_busy(False)
            if title == ov.current_chat():
                ov.show_cached(None)
            # 点开/切到这个会话且最后是我：根据会话内容生成续聊备选；自己刚在当前会话发消息则仍等待
            if just_opened and maybe_followup(title):
                continue
            if title == ov.current_chat():
                ov.set_status("你已回复，等待对方的新消息")


def tick():
    try:
        drain()
        while not update_result.empty():
            latest, url = update_result.get()
            ov.set_update(latest, url)
        while not results.empty():
            kind, r, title, revision, *rest = results.get()
            mode = rest[0] if rest else "reply"
            state["busy"] = False
            if state["rerun"]:  # 分析期间又来了新消息，接着跑最新的
                item, state["rerun"] = state["rerun"], None
                if len(item) == 3:
                    t, msgs, next_mode = item
                else:
                    (t, msgs), next_mode = item, "reply"
                if next_mode == "followup":
                    start_followup(t, msgs)
                else:
                    start_analyze(t, msgs)
                continue
            if revision != chat_of(title)["rev"]:  # 这个会话后来又说话了，这份结果过期了
                ov.set_busy(False)
                continue
            if kind == "ok":
                chat_of(title)["result"] = r  # 先存着；正看着这个会话才立刻贴上去
                if r.get("mode") == "followup":
                    chat_of(title)["followup_result"] = r
                    chat_of(title)["followup_rev"] = chat_of(title)["rev"]
                else:
                    chat_of(title)["followup_result"] = None
                    chat_of(title)["followup_rev"] = None
                if title == ov.current_chat():
                    ov.show(r)
                else:
                    ov.set_busy(False)
            else:
                ov.set_busy(False)
                if mode == "followup":
                    if title == ov.current_chat():
                        ov.set_status("续聊话题生成失败，可切回此会话再试。", "error")
                        ov.log(r)
                else:
                    ov.set_status("生成失败，请检查网络和服务设置；新消息到来后会重试。", "error")
                    ov.log(r)
    except Exception:
        traceback.print_exc()  # 一帧出错不退出
    ov.after(50, tick)


if __name__ == "__main__":  # Windows 的 spawn 会让子进程重新执行本文件，没这行就无限套娃开进程
    multiprocessing.freeze_support()  # 打包成 exe 后 spawn 出来的子进程会重跑一遍 exe，没这行就无限弹界面
    ctypes.windll.user32.SetProcessDPIAware()
    q = multiprocessing.Queue()
    capture_on = multiprocessing.Event()  # 父子进程共用的开关，置位=采集
    debug_on = multiprocessing.Event()  # 同上，置位=子进程往队列里送整帧给调试窗
    child = dbg = None
    ov = Overlay(on_fill=fill_reply, on_toggle_capture=on_toggle_capture,
                 on_target_change=on_target_change, on_toggle_debug=set_debug,
                 on_language_changed=on_language_changed,
                 on_relationship_change=on_relationship_change,
                 on_capture_target=on_capture_target,
                 result_of=lambda t: chats.get(t, {}).get("result"))
    try:
        state["hwnd"], found = find_chat_hwnd(settings.capture_profile())
        state["app"] = found.key
    except RuntimeError:
        ov.set_capture(False, "未找到采集对象窗口，打开后点标题栏开关（或到设置标记新对象）")
    else:
        # 启动默认暂停采集，不自动读取聊天；点标题栏开关后才开始
        capture_on.clear()
        ov.set_capture(False, "采集已暂停，点标题栏开关开始")
    # 网页档案只出候选+复制：按当前档案通知界面隐藏填入按钮
    _cur = profiles.load(settings.capture_profile()) or {}
    ov.set_capture_fill_enabled(bool(_cur.get("fill_enabled", True)))
    if settings.debug_view():  # 上次开着就直接开回来
        set_debug(True)
    if not settings.has_key():
        ov.set_status("请先在设置中配置模型", "warning")
        ov.after(0, ov.open_settings)
    if settings.check_update() and update.parse_version(VERSION):  # 开发版没有版本号，不查也不烦源码用户
        threading.Thread(target=check_update_bg, daemon=True).start()
    if settings.chatlog_enabled():  # 本机对话记录 + 蒸馏：开关开才在启动后台整理一次
        spawn_bg(distill_bg, ())
    ov.after(50, tick)
    try:
        ov.run()
    finally:
        state["shutdown"] = True
        capture_on.clear()
        # 退出时等后台任务收尾，再停采集子进程（在线版不加载本地模型）
        for t in list(state["threads"]):
            try:
                t.join(timeout=2)
            except Exception:
                pass
        if child is not None:
            child.terminate()
            child.join(timeout=3)
