# -*- coding: utf-8 -*-
"""找聊天窗口 + Windows Graphics Capture 盯着它 + 从帧里定位消息区。帧全程内存，绝不落盘。"""
import ctypes
import os
import threading
import time
from ctypes import wintypes

import numpy as np

from app import chatapps, profiles

u32 = ctypes.windll.user32


def find_chat_hwnd(want=None):
    """枚举可见顶层窗口，按采集档案认出聊天窗口，返回 (hwnd, ChatApp)。
    want 可以是 ChatApp（旧接口）、档案 key 字符串（新），None = 按档案顺序取第一个命中的。
    网页档案靠 title_contains/title_not 区分站点；桌面档案靠进程名 + 主窗口标题。"""
    k32 = ctypes.windll.kernel32
    found = []

    def exe_of(pid):
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        buf, size = ctypes.create_unicode_buffer(1024), ctypes.c_uint(1024)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        return os.path.basename(buf.value).lower() if ok else ""

    want_app = want if isinstance(want, chatapps.ChatApp) else None
    want_key = want if isinstance(want, str) else None

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        pid = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = exe_of(pid.value)
        title = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, title, 256)
        rect = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(rect))
        area = (rect.right - rect.left) * (rect.bottom - rect.top)
        if want_app is not None:
            # 旧接口：按进程名认同一个 ChatApp
            if chatapps.by_exe(exe) is want_app or exe in want_app.exes:
                found.append((hwnd, title.value, area, want_app))
        else:
            app = profiles.match_window(hwnd, exe, title.value, want_key)
            if app:
                found.append((hwnd, title.value, area, app))
        return True

    u32.EnumWindows(cb, 0)
    if not found:
        raise RuntimeError("没找到聊天窗口，开着吗？")
    # 同一档案可能命中多个窗口（网页多个标签/微信工具窗）：按档案分组，挑面积最大的那个
    groups = {}
    for f in found:
        groups.setdefault(f[3].key, []).append(f)
    for key in groups:
        mine = groups[key]
        app = mine[0][3]
        if app.main_title:  # 桌面档案的主窗口标题精确匹配优先
            hit = next((f for f in mine if f[1] == app.main_title), None)
            if hit:
                return hit[0], app
        rooms = [f for f in mine if f[1] not in app.skip_titles] or mine
        best = max(rooms, key=lambda f: f[2])
        return best[0], app
    raise RuntimeError("没找到聊天窗口，开着吗？")


def find_wechat_hwnd():
    """老名字：只返回 hwnd，给还没改过来的调用方用。"""
    return find_chat_hwnd()[0]


def grab_window(hwnd):
    """标记工具用：同步抓指定窗口一帧 RGB（GDI BitBlt，帧只在内存，不落盘）。
    窗口须可见未遮挡；失败返回 None。"""
    _GdiCapture._setup()
    cap = object.__new__(_GdiCapture)
    cap.hwnd = hwnd
    try:
        return cap._grab()
    except Exception:
        return None


def unminimize(hwnd):
    """Windows 不渲染最小化的窗口，什么截图法都拿不到画面。发现被最小化就无激活还原，再压到所有窗口最底下——
    看着跟收起来一样，但 DWM 继续画。不抢焦点、不动大小位置。返回是否动了手。"""
    if not u32.IsIconic(hwnd):
        return False
    u32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    u32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM, SWP_NOSIZE|SWP_NOMOVE|SWP_NOACTIVATE
    return True


def chat_area(full, header_h=60):
    """消息列表区 (x0, y_top, x1, y_in, 面板底色, y_pane)，全靠像素锚点，不写死坐标，深浅主题通用：
    - 面板底色 = 右半边最常见的颜色（抽样算，全量 np.unique 在 2560 宽的图上要半秒）
    - 面板左/右边界 = 第一/最后一根「底色占比 > 30%」的列（联系人列表是另一种底色，占比 0）
    - y_pane = 面板第一行；会话名就印在 y_pane~y_top 这条头部里（公告条也在里面）
    - 横向分隔线 = 整行单色且非底色；输入框顶 y_in = 面板 45% 高度以下第一根；
      公告条下面那根（有的话）= 消息区顶 y_top，没有就用 header_h
    认不出（窗口太小 / 拖到一半布局没铺好）返回 None。
    ponytail: 输入框拉高超过面板一半会认错；header_h 按 100% DPI 给的，缩放了按比例调。"""
    H, W = full.shape[:2]
    right = full[::8, W // 2::8].reshape(-1, 3)
    vals, cnt = np.unique(right, axis=0, return_counts=True)
    bg = vals[cnt.argmax()]
    isbg = np.abs(full.astype(int) - bg).sum(-1) <= 6
    col = isbg[H // 4: H * 3 // 4].mean(0)
    x0 = int(np.argmax(col > 0.3))
    x1 = W - int(np.argmax(col[::-1] > 0.3))
    row = isbg[:, x0:x1].mean(1)
    y0 = int(np.argmax(row > 0.9))
    y1 = H - int(np.argmax(row[::-1] > 0.9))
    band = full[y0:y1, x0:x1].astype(int)
    seps = y0 + np.where((band.std(axis=(1, 2)) < 4) & (row[y0:y1] < 0.1))[0]
    seps = [int(s) for i, s in enumerate(seps) if i == 0 or s - seps[i - 1] > 3]
    below = [s for s in seps if s > y0 + 0.45 * (y1 - y0)]
    y_in = below[0] if below else y1
    above = [s for s in seps if y0 + header_h < s < y_in - 50]
    y_top = above[-1] if above else y0 + header_h
    if x1 - x0 < 100 or y_in - y_top < 40:
        return None
    return x0, y_top, x1, y_in, bg, y0


class Capture:
    """WGC 盯窗口。采集线程只做「跟上一帧比」；settled() 在画面停稳后交出整帧，中间帧（滚动动画、
    新消息滑入的半截气泡）全跳过。动图表情永远停不稳，所以最多等 max_wait 秒照样交。"""

    def __init__(self, hwnd, settle=0.25, max_wait=1.0):
        self.hwnd = hwnd
        self.settle, self.max_wait = settle, max_wait
        self.shape = self.area = self.last = self.pending = None
        self.t = self.t0 = 0.0
        self._gdi = None
        self._fallback_reason = ""
        try:
            from windows_capture import WindowsCapture

            # 包装层默认 cursor_capture=True，会去调 SetIsCursorCaptureEnabled。
            # 这个属性要 Win10 2004（build 19041）才有，1909 及更早直接抛 CursorConfigUnsupported。
            # 显式 None 走系统默认，不去切换；draw_border 同理。
            cap = WindowsCapture(cursor_capture=None, draw_border=None, window_hwnd=hwnd)
            cap.event(self.on_frame_arrived)
            cap.event(self.on_closed)
            self.ctl = cap.start_free_threaded()
        except Exception as exc:
            # 某些远程/受限桌面会话里 WGC 创建 GraphicsCaptureItem 失败（本机实测报
            # Failed to convert item to `GraphicsCaptureItem`），退回 GDI 屏幕位图抓窗口矩形。
            # 回退只适用于窗口可见、未被其它窗口遮挡的情况；帧仍全程只在内存。
            self._fallback_reason = str(exc)
            self._gdi = _GdiCapture(hwnd, settle=settle, max_wait=max_wait)

    def on_frame_arrived(self, frame, control):
        full = np.ascontiguousarray(frame.frame_buffer[:, :, :3][:, :, ::-1])  # BGRA → RGB；缓冲区回调后就没了，必须拷
        if full.max() == 0:
            return
        if self.area is None or full.shape != self.shape:
            self.shape, self.area = full.shape, chat_area(full)
        if self.area is None:
            return
        x0, y0, x1, y1 = self.area[:4]  # 拿上一次的消息区做 diff 就够了，光标闪烁在输入框里，不算变化
        # ponytail: diff 不含头部——公告条会滚动，带上它就永远停不稳。切会话时消息区必然也变，照样出帧。
        chat = full[y0:y1, x0:x1]
        if self.last is not None and np.array_equal(chat, self.last):
            return
        self.last = chat
        if self.pending is None:
            self.t0 = time.perf_counter()
        self.pending, self.t = full, time.perf_counter()

    def on_closed(self):
        pass

    def settled(self):
        """停稳了就返回整帧，否则 None。"""
        if self._gdi is not None:
            return self._gdi.settled()
        if self.pending is None:
            return None
        now = time.perf_counter()
        if now - self.t < self.settle and now - self.t0 < self.max_wait:
            return None
        full, self.pending = self.pending, None
        return full

    def alive(self):
        if self._gdi is not None:
            return self._gdi.alive()
        return not self.ctl.is_finished()

    def stop(self):
        if self._gdi is not None:
            self._gdi.stop()
            return
        self.ctl.stop()

    def wait(self):
        if self._gdi is not None:
            self._gdi.wait()
            return
        self.ctl.wait()  # 采集线程若是报错死的，这里把错误抛出来


class _GdiCapture:
    """WGC 不可用时的回退：优先 PrintWindow 抓目标窗口自身内容（不受遮挡/其它窗口压在上面影响），
    失败/全黑才退回按窗口矩形从屏幕 DC BitBlt。帧只在内存，不落盘。

    与 WGC 版 Capture 保持同一套 settled()/alive()/stop()/wait() 接口。
    """

    BGRA_TO_RGB = 0x00CC0020 | 0x40000000  # SRCCOPY | CAPTUREBLT
    PW_FULLCONTENT = 0x00000002  # PrintWindow 标志：抓完整窗口内容（含 DWM 合成）

    def __init__(self, hwnd, settle=0.25, max_wait=1.0):
        self.hwnd = hwnd
        self.settle, self.max_wait = settle, max_wait
        self.shape = self.area = self.last = self.pending = None
        self.t = self.t0 = 0.0
        self._stop_evt = threading.Event()
        self._done_evt = threading.Event()
        self._setup()
        self._thread = threading.Thread(target=self._run, name="jev-gdi-capture", daemon=True)
        self._thread.start()

    @staticmethod
    def _setup():
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        u.GetDC.restype = ctypes.c_void_p
        u.GetDC.argtypes = (ctypes.c_void_p,)
        g.CreateCompatibleDC.restype = ctypes.c_void_p
        g.CreateCompatibleDC.argtypes = (ctypes.c_void_p,)
        g.CreateDIBSection.restype = ctypes.c_void_p
        g.CreateDIBSection.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
                                       ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint)
        g.SelectObject.restype = ctypes.c_void_p
        g.SelectObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        g.BitBlt.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
        for fn in (g.DeleteObject, g.DeleteDC):
            fn.argtypes = (ctypes.c_void_p,)
        u.ReleaseDC.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        u.PrintWindow.restype = ctypes.c_bool
        u.PrintWindow.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)

    class _BMI(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    def _bounds(self):
        r = wintypes.RECT()
        dwm = ctypes.windll.dwmapi
        ok = dwm.DwmGetWindowAttribute(ctypes.c_void_p(self.hwnd), ctypes.c_uint(9),
                                       ctypes.byref(r), ctypes.c_uint(ctypes.sizeof(r)))
        if ok != 0 or r.right <= r.left or r.bottom <= r.top:
            u32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r

    def _grab(self):
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        r = self._bounds()
        width, height = r.right - r.left, r.bottom - r.top
        if width <= 0 or height <= 0:
            return None
        hdc = u.GetDC(0)
        if not hdc:
            return None
        mdc = hbm = old = None
        try:
            mdc = g.CreateCompatibleDC(hdc)
            bmi = self._BMI(ctypes.sizeof(self._BMI), width, -height, 1, 32, 0)
            bits = ctypes.c_void_p()
            hbm = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not mdc or not hbm or not bits:
                return None
            old = g.SelectObject(mdc, hbm)
            # 先试 PrintWindow：直接抓目标窗口自身内容，别的窗口压在上面也只采它
            used_print = False
            try:
                if u.IsIconic(self.hwnd):  # 最小化窗口不渲染，先无激活还原（保持后台）
                    u.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
                    u.SetWindowPos(self.hwnd, 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM
                if u.PrintWindow(ctypes.c_void_p(self.hwnd), ctypes.c_void_p(mdc), self.PW_FULLCONTENT):
                    used_print = True
            except Exception:
                used_print = False
            if not used_print:
                # 回退：从屏幕 DC 抓窗口矩形（要求窗口可见未遮挡）
                if not g.BitBlt(mdc, 0, 0, width, height, hdc, r.left, r.top, self.BGRA_TO_RGB):
                    return None
            buf = ctypes.string_at(bits, width * height * 4)
            img = np.frombuffer(buf, np.uint8).reshape(height, width, 4)[:, :, 2::-1].copy()
            # PrintWindow 对部分窗口返回全黑：回退屏幕 BitBlt 重抓一次
            if used_print and img.size and img.max() == 0:
                g.BitBlt(mdc, 0, 0, width, height, hdc, r.left, r.top, self.BGRA_TO_RGB)
                buf = ctypes.string_at(bits, width * height * 4)
                img = np.frombuffer(buf, np.uint8).reshape(height, width, 4)[:, :, 2::-1].copy()
            return img
        finally:
            if mdc and old:
                g.SelectObject(mdc, old)
            if hbm:
                g.DeleteObject(hbm)
            if mdc:
                g.DeleteDC(mdc)
            u.ReleaseDC(0, hdc)

    def _run(self):
        try:
            while not self._stop_evt.is_set():
                u = ctypes.windll.user32
                if not u.IsWindow(self.hwnd):
                    break
                full = self._grab()
                if full is not None and full.size and full.max() != 0:
                    if self.area is None or full.shape != self.shape:
                        self.shape, self.area = full.shape, chat_area(full)
                    if self.area is not None:
                        x0, y0, x1, y1 = self.area[:4]
                        chat = full[y0:y1, x0:x1]
                        if self.last is None or not np.array_equal(chat, self.last):
                            self.last = chat
                            if self.pending is None:
                                self.t0 = time.perf_counter()
                            self.pending, self.t = full, time.perf_counter()
                self._stop_evt.wait(0.05)
        finally:
            self._done_evt.set()

    def settled(self):
        if self.pending is None:
            return None
        now = time.perf_counter()
        if now - self.t < self.settle and now - self.t0 < self.max_wait:
            return None
        full, self.pending = self.pending, None
        return full

    def alive(self):
        return not self._done_evt.is_set()

    def stop(self):
        self._stop_evt.set()

    def wait(self):
        self._thread.join(timeout=2.0)
