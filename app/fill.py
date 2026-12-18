# -*- coding: utf-8 -*-
"""把选中的候选填进微信输入框：写剪贴板 → 点输入框 → Ctrl+V。绝不发回车、绝不点发送。"""
import ctypes
import ctypes.wintypes as w
import time

u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32

# 64 位下 ctypes.windll 默认 restype 是 32 位 c_int，而 GlobalAlloc 返回 64 位 HGLOBAL——
# 不声明类型句柄会被截断成垃圾值，GlobalLock(垃圾) 返回 NULL，memmove(NULL,…) 就是
# "access violation writing 0x0"。所有带句柄/指针的函数必须显式声明。
k32.GlobalAlloc.restype = ctypes.c_void_p
k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalLock.argtypes = [ctypes.c_void_p]
k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
k32.GlobalFree.argtypes = [ctypes.c_void_p]
u32.SetClipboardData.restype = ctypes.c_void_p
u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]


def set_clipboard(text):
    """写剪贴板。剪贴板可能被别的程序占着（剪贴板管理器、截图工具），重试几次。"""
    data = text.encode("utf-16-le") + b"\0\0"
    for attempt in range(10):
        if not u32.OpenClipboard(None):
            time.sleep(0.05)
            continue
        try:
            u32.EmptyClipboard()
            h = k32.GlobalAlloc(0x2, len(data))  # GMEM_MOVEABLE
            if not h:
                raise RuntimeError("GlobalAlloc 失败")
            p = k32.GlobalLock(h)
            if not p:
                k32.GlobalFree(h)
                raise RuntimeError("GlobalLock 失败")
            ctypes.memmove(p, data, len(data))
            k32.GlobalUnlock(h)
            if not u32.SetClipboardData(13, h):  # CF_UNICODETEXT；成功后句柄归系统，不能 Free
                k32.GlobalFree(h)
                raise RuntimeError(f"SetClipboardData 失败 (attempt {attempt})")
            return
        finally:
            u32.CloseClipboard()
    raise RuntimeError("OpenClipboard 连续失败，剪贴板被其他程序占用")


def fill(hwnd, area, text):
    """area = 消息区 (x0, y0, x1, y1)；输入框就在底线 y1 下面。"""
    from app.capture import unminimize

    set_clipboard(text)
    r = w.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:  # 扩展边界，跟 WGC 帧对齐
        u32.GetWindowRect(hwnd, ctypes.byref(r))
    x0, _, _, y1 = area
    # 新版微信（4.x / Qt）分隔线下先是一排工具栏（表情/文件/截图/通话），然后才是文字输入区；
    # 旧固定 +40px 会点到工具栏上，输入框不获焦，Ctrl+V 就没地方落。改为取分隔线以下区域的中部，
    # 横向仍靠左（避开右下角「发送」按钮）；老版微信输入区中部同样是文字区。
    window_height = max(1, r.bottom - r.top)
    input_region_height = max(1, window_height - y1)
    offset_y = max(60, int(input_region_height * 0.45))
    cx, cy = r.left + x0 + 60, r.top + y1 + offset_y
    unminimize(hwnd)

    # SetForegroundWindow 有前台窗口保护，普通后台进程会被拒；AttachThreadInput 绕过
    fg = u32.GetForegroundWindow()
    if fg != hwnd:
        fg_tid = u32.GetWindowThreadProcessId(fg, None)
        our_tid = k32.GetCurrentThreadId()
        u32.AttachThreadInput(our_tid, fg_tid, True)
        try:
            u32.BringWindowToTop(hwnd)
        except Exception:
            pass
        u32.SetForegroundWindow(hwnd)
        u32.AttachThreadInput(our_tid, fg_tid, False)
        time.sleep(0.25)  # 给微信一点时间响应前台切换
    if u32.GetForegroundWindow() != hwnd:
        raise RuntimeError("无法把聊天窗口切到前台，请点击一下聊天窗口后重试")

    old = w.POINT()
    u32.GetCursorPos(ctypes.byref(old))
    u32.SetCursorPos(cx, cy)
    time.sleep(0.1)
    u32.mouse_event(0x2, 0, 0, 0, 0)  # 左键按下
    u32.mouse_event(0x4, 0, 0, 0, 0)  # 抬起
    time.sleep(0.18)  # 等新版微信的输入区接管焦点
    u32.SetCursorPos(old.x, old.y)
    time.sleep(0.08)
    if u32.GetForegroundWindow() != hwnd:
        raise RuntimeError("点击输入框后聊天窗口失去前台焦点")

    def key(vk, up=False):
        # 带上扫描码，Qt/新版微信对只有虚拟键码的合成键盘事件有时不响应
        scan = u32.MapVirtualKeyW(vk, 0)
        u32.keybd_event(vk, scan, 2 if up else 0, 0)

    # 光标移到已有文本的绝对末尾：点击落在文字中间时 caret 会插在中间，
    # 连续多次填入就串行错乱；Ctrl+End 保证新内容永远追加在最后
    key(0x11)          # Ctrl 按下
    key(0x23)          # End 按下（VK_END）
    key(0x23, True)    # End 抬起
    key(0x11, True)    # Ctrl 抬起
    time.sleep(0.12)
    key(0x11)          # Ctrl
    time.sleep(0.06)
    key(0x56)          # V
    time.sleep(0.06)
    key(0x56, True)
    time.sleep(0.05)
    key(0x11, True)
    time.sleep(0.12)
    # 到此为止。发不发、改不改，人来。
