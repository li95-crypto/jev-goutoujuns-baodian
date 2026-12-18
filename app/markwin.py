# -*- coding: utf-8 -*-
"""采集对象标记工具（V1.0.3）：仿调试视图，抓一帧目标窗口，让用户自己框选/取色生成采集档案。

两种界面：
  1) 截图窗口 MarkDialog：独立窗口显示目标窗口截图，在截图上框选消息区、点取我/对方气泡颜色。
  2) 全屏覆盖 MarkOverlay：无边框半透明铺满屏幕，直接在真实窗口画面上框选/取色。
两者产出同一份档案 dict，交给 app.profiles.save 落盘。帧只在内存画，不落盘。

V1.0.3 修复：框统一用「图片坐标」存（此前混用控件坐标导致框错位/尺寸偏）；
已画好的框可拖动移动、拖右下角缩放；加「清除重来」按钮；默认只标记微信或自定义对象。
"""
from __future__ import annotations

import ctypes
import json
from datetime import datetime

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QHBoxLayout, QLabel, QPushButton,
    QRadioButton, QVBoxLayout, QWidget, QListWidget, QDialog,
)

from app import profiles
from app.capture import grab_window, chat_area
from app.ocr import Reader as _Reader

# 调试视图同款识别框配色（绿=我/蓝=对方/灰=过滤/橙=人名/红=图片/黄=小字）
_DETECT_COLOR = {"me": "#18794e", "her": "#1f6fd0", "gray": "#8a8a8a",
                 "name": "#e08b18", "image": "#d0342c", "tiny": "#d4b106"}

# 取色时周围采样窗口半径（取中位数，避开渐变/抗锯齿边）
_SAMPLE_R = 4
_STEPS = ("area", "me", "her", "head")  # 框消息区 → 点我的气泡 → 点对方气泡 → 框头部（可跳过）
_BOX_STEPS = ("area", "head")
_STEP_HINT = {
    "area": "① 拖拽框选「消息区」（只框聊天消息那块，不含输入框和顶部标题）",
    "me": "② 在「我发出」的气泡底色上点一下（取我的颜色）",
    "her": "③ 在「对方」的气泡底色上点一下（取对方颜色，用于区分）",
    "head": "④ 拖拽框选「顶部会话名区域」（可跳过：直接点「完成」）",
}
_STEP_COLOR = {"area": "#1f6fd0", "me": "#18794e", "her": "#d0342c", "head": "#8b5cf6"}
_HANDLE = 10  # 右下角缩放手柄大小（图片坐标 px）


def _pos_file():
    return profiles.data_dir().parent / "window_pos.json"


def load_pos(name: str):
    """读窗口上次的 (x,y,w,h)；没有返回 None。"""
    try:
        data = json.loads(_pos_file().read_text(encoding="utf-8"))
        v = data.get(name)
        if v and len(v) == 4:
            return tuple(int(x) for x in v)
    except Exception:
        pass
    return None


def save_pos(name: str, x: int, y: int, w: int, h: int):
    """记住窗口位置，下次打开还在桌面原处（可拖动到任意位置）。"""
    try:
        p = _pos_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data[name] = [int(x), int(y), int(w), int(h)]
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def sample_rgb(img: np.ndarray, x: int, y: int, r: int = _SAMPLE_R) -> list[int]:
    """点周围 (2r+1)² 的中位数颜色，避开渐变/抗锯齿边缘。"""
    h, w = img.shape[:2]
    x0, x1 = max(0, x - r), min(w, x + r + 1)
    y0, y1 = max(0, y - r), min(h, y + r + 1)
    pix = img[y0:y1, x0:x1].reshape(-1, 3)
    if pix.size == 0:
        return [0, 0, 0]
    return [int(v) for v in np.median(pix, axis=0)]


def detect_boxes(img: np.ndarray) -> list[tuple]:
    """按调试视图同款规则跑一次 OCR，返回 [(x0,y0,x1,y1,kind,text)]（图片坐标）。
    画在标记画布上当参照：绿=我、蓝=对方、灰=过滤，用户照着框选/取色即可。失败返回空。"""
    try:
        area = chat_area(img)
        if area is None:
            return []
        x0, y0, x1, y1, bg, _y_pane = area
        reader = _Reader(profiles.get("wechat"))  # 标记还没产出档案，先用微信默认规则识别
        reader.read(img[y0:y1, x0:x1], bg)  # 内部把分类记进 last_boxes
        return [(x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3], b[4], b[5])
                for b in reader.last_boxes]
    except Exception:
        return []


def normalize_rect(rect: QRect, img_w: int, img_h: int) -> list[float]:
    """图片坐标矩形 → 0~1 归一化 [x0,y0,x1,y1]。"""
    if img_w <= 0 or img_h <= 0:
        return [0.0, 0.0, 1.0, 1.0]
    return [round(max(0.0, rect.left() / img_w), 4), round(max(0.0, rect.top() / img_h), 4),
            round(min(1.0, rect.right() / img_w), 4), round(min(1.0, rect.bottom() / img_h), 4)]


class _MarkCanvas(QWidget):
    """显示一帧截图，支持框选/移动/缩放矩形与点取颜色；两种界面共用。

    所有 box 坐标一律是「图片坐标」（0..w, 0..h），与控件缩放无关；paintEvent 统一
    ox + x*s 换算到控件坐标，normalize_rect 直接除以图片宽高。这样框位置和尺寸才准。
    """

    def __init__(self, img: np.ndarray, parent=None, on_step=None):
        super().__init__(parent)
        self.on_step = on_step
        self.img = img
        self.h, self.w = img.shape[:2]
        self.qimg = QImage(img.tobytes(), self.w, self.h, self.w * 3, QImage.Format_RGB888).copy()
        # 按调试视图规则先跑一次识别，把框画在画布上供参照（绿=我/蓝=对方/灰=过滤）
        self.detected = detect_boxes(img)
        self.step = 0
        self.boxes = {}   # "area"/"head" -> QRect（图片坐标）
        self.colors = {}  # "me"/"her" -> [r,g,b]
        self.drag = None  # (mode, kind, start_img_point, cur_img_point, orig_rect)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)

    def _scale(self):
        s = min(self.width() / self.w, self.height() / self.h)
        ox = (self.width() - self.w * s) / 2
        oy = (self.height() - self.h * s) / 2
        return s, ox, oy

    def _to_img(self, pt: QPoint) -> QPoint:
        """控件坐标 → 图片坐标（统一整数，避免累积误差）。"""
        s, ox, oy = self._scale()
        return QPoint(int((pt.x() - ox) / s), int((pt.y() - oy) / s))

    def _img_rect(self, r: QRect) -> QRectF:
        """图片坐标矩形 → 控件绘制矩形。"""
        s, ox, oy = self._scale()
        return QRectF(ox + r.left() * s, oy + r.top() * s, r.width() * s, r.height() * s)

    def reset(self):
        """清除重来：清空所有框和颜色，回到第一步。"""
        self.boxes.clear()
        self.colors.clear()
        self.step = 0
        self.drag = None
        self._bump()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#141816"))
        s, ox, oy = self._scale()
        p.drawImage(QRectF(ox, oy, self.w * s, self.h * s), self.qimg)
        # 调试视图识别框（细线参照）：用户照着绿框取我的颜色、蓝框取对方颜色
        if self.detected:
            for bx0, by0, bx1, by1, dkind, _text in self.detected:
                p.setPen(QPen(QColor(_DETECT_COLOR.get(dkind, "#ffffff")), 1))
                p.drawRect(self._img_rect(QRect(bx0, by0, bx1 - bx0, by1 - by0)))
        for kind in _BOX_STEPS:
            r = self.boxes.get(kind)
            if r is None:
                continue
            p.setPen(QPen(QColor(_STEP_COLOR[kind]), 2))
            p.drawRect(self._img_rect(r))
            # 右下角画个小手柄，提示可拖动缩放
            hx, hy = ox + r.right() * s, oy + r.bottom() * s
            p.fillRect(QRectF(hx - 5, hy - 5, 10, 10), QColor(_STEP_COLOR[kind]))
        if self.drag is not None:
            mode, kind, start, cur, orig = self.drag
            r = QRect(start, cur).normalized() if mode == "new" else self._drag_rect(start, cur, orig, mode)
            p.setPen(QPen(QColor(_STEP_COLOR[kind]), 2, Qt.DashLine))
            p.drawRect(self._img_rect(r))
        for kind in ("me", "her"):
            rgb = self.colors.get(kind)
            if rgb:
                p.setPen(QColor(*rgb))
                p.drawText(8, 20 + (0 if kind == "me" else 18), f"{kind}: {tuple(rgb)}")

    @staticmethod
    def _near_handle(pt: QPoint, r: QRect) -> bool:
        """点是否落在框右下角缩放手柄内。"""
        return abs(pt.x() - r.right()) <= _HANDLE and abs(pt.y() - r.bottom()) <= _HANDLE

    @staticmethod
    def _drag_rect(start: QPoint, cur: QPoint, orig: QRect, mode: str) -> QRect:
        """按拖动模式算新矩形（图片坐标）。"""
        if mode == "move":
            dx, dy = cur.x() - start.x(), cur.y() - start.y()
            return QRect(orig.left() + dx, orig.top() + dy, orig.width(), orig.height())
        if mode == "resize":
            x1, y1 = max(orig.left() + 20, cur.x()), max(orig.top() + 20, cur.y())
            return QRect(orig.left(), orig.top(), x1 - orig.left(), y1 - orig.top())
        return QRect(start, cur).normalized()

    def mousePressEvent(self, event: QMouseEvent):
        pt = self._to_img(event.position().toPoint())
        kind = _STEPS[self.step] if self.step < len(_STEPS) else None
        # 1) 取色步骤（me/her）优先：点哪取哪，绝不被已有框的拖动拦截（否则第②步取色没法用）
        if kind in ("me", "her"):
            self.colors[kind] = sample_rgb(self.img, pt.x(), pt.y())
            self.step += 1
            self._bump()
            self.update()
            return
        # 2) 框步骤/已完成：先判断是否点中已有框：右下角手柄=缩放，框内=移动
        for bk in _BOX_STEPS:
            r = self.boxes.get(bk)
            if r is None:
                continue
            if self._near_handle(pt, r):
                self.drag = ("resize", bk, pt, pt, QRect(r))
                return
            if r.contains(pt):
                self.drag = ("move", bk, pt, pt, QRect(r))
                return
        # 3) 否则按当前步骤新增框
        if kind in _BOX_STEPS:
            self.drag = ("new", kind, pt, pt, None)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self.drag is not None:
            pt = self._to_img(event.position().toPoint())
            mode, kind, start, _, orig = self.drag
            self.drag = (mode, kind, start, pt, orig)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self.drag is None:
            return
        mode, kind, start, _, orig = self.drag
        pt = self._to_img(event.position().toPoint())
        if mode == "new":
            r = QRect(start, pt).normalized()
            if r.width() >= 20 and r.height() >= 20:  # 太小的误点不算框
                self.boxes[kind] = r
                self.step += 1
                self._bump()
        else:
            self.boxes[kind] = self._drag_rect(start, pt, orig, mode)
        self.drag = None
        self.update()

    def _bump(self):
        if self.on_step:
            self.on_step(self.hint())

    def hint(self) -> str:
        if self.step < len(_STEPS):
            return _STEP_HINT[_STEPS[self.step]]
        return "都已标记：可拖动框微调、拖右下角缩放；点「完成并保存」保存"

    def to_profile(self, base: dict, key: str, name: str) -> dict:
        """把标记结果合并进基础档案。"""
        data = dict(base)
        data["key"] = key
        data["name"] = name
        data["marked"] = True
        area = self.boxes.get("area")
        if area is not None:
            data["fixed_area"] = normalize_rect(area, self.w, self.h)
        head = self.boxes.get("head")
        if head is not None:
            data["head_area"] = normalize_rect(head, self.w, self.h)
        if "me" in self.colors:
            data["me_rgb"] = self.colors["me"]
        if "her" in self.colors:
            data["her_rgb"] = self.colors["her"]
        return data


class MarkDialog(QWidget):
    """界面一：独立窗口显示目标窗口截图，在截图上框选/取色。"""

    def __init__(self, hwnd, exe, title, base: dict, on_saved=None):
        super().__init__()
        self.base, self.on_saved = base, on_saved
        self.hwnd, self.exe, self.title = hwnd, exe, title
        self.setWindowTitle("标记采集对象 · 截图窗口")
        pos = load_pos("mark_dialog")
        if pos:
            self.setGeometry(*pos)
        else:
            self.resize(900, 680)
        img = grab_window(hwnd)
        if img is None:
            raise RuntimeError("抓不到目标窗口画面，请确认窗口可见且未被遮挡")
        self.hint = QLabel(_STEP_HINT["area"])
        self.canvas = _MarkCanvas(img, self, on_step=lambda text: self.hint.setText(text))
        lay = QVBoxLayout(self)
        lay.addWidget(self.hint)
        lay.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        self.nameEdit = QComboBox()
        self.nameEdit.setEditable(True)
        self.nameEdit.addItem(base.get("name") or "自定义对象")
        row.addWidget(QLabel("名称"))
        row.addWidget(self.nameEdit, 1)
        clear = QPushButton("清除重来")
        clear.clicked.connect(self.canvas.reset)
        row.addWidget(clear)
        self.finish = QPushButton("完成并保存")
        self.finish.clicked.connect(self._finish)
        row.addWidget(self.finish)
        lay.addLayout(row)
        self.canvas.setFocus()

    def closeEvent(self, event):
        save_pos("mark_dialog", self.x(), self.y(), self.width(), self.height())
        super().closeEvent(event)

    def _finish(self):
        key = self.base.get("key") or "custom"
        name = self.nameEdit.currentText().strip() or "自定义对象"
        data = self.canvas.to_profile(self.base, key, name)
        profiles.save(data)
        if self.on_saved:
            self.on_saved(data)
        self.close()


class MarkOverlay(QWidget):
    """界面二：全屏半透明覆盖，直接在真实窗口画面上框选/取色。Esc 取消。"""

    def __init__(self, hwnd, exe, title, base: dict, on_saved=None):
        super().__init__()
        self.base, self.on_saved = base, on_saved
        self.hwnd, self.exe, self.title = hwnd, exe, title
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowState(Qt.WindowFullScreen)
        img = grab_window(hwnd)
        if img is None:
            raise RuntimeError("抓不到目标窗口画面，请确认窗口可见且未被遮挡")
        self.hint = QLabel(_STEP_HINT["area"])
        self.canvas = _MarkCanvas(img, self, on_step=lambda text: self.hint.setText(text))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.hint.setStyleSheet("background:#18794e;color:white;padding:6px;")
        lay.addWidget(self.hint)
        lay.addWidget(self.canvas, 1)
        bar = QHBoxLayout()
        self.nameEdit = QComboBox()
        self.nameEdit.setEditable(True)
        self.nameEdit.addItem(base.get("name") or "自定义对象")
        bar.addWidget(self.nameEdit, 1)
        clear = QPushButton("清除重来")
        clear.clicked.connect(self.canvas.reset)
        bar.addWidget(clear)
        done = QPushButton("完成并保存")
        done.clicked.connect(self._finish)
        bar.addWidget(done)
        cancel = QPushButton("取消(Esc)")
        cancel.clicked.connect(self.close)
        bar.addWidget(cancel)
        lay.addLayout(bar)
        self.setWindowOpacity(0.96)
        self.canvas.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def _finish(self):
        key = self.base.get("key") or "custom"
        name = self.nameEdit.currentText().strip() or "自定义对象"
        data = self.canvas.to_profile(self.base, key, name)
        profiles.save(data)
        if self.on_saved:
            self.on_saved(data)
        self.close()


def pick_target(exe: str, title: str) -> dict:
    """按当前窗口的进程名/标题选一个最接近的档案作为标记起点（改它或另存新对象）。"""
    for d in profiles.list_all():
        exes = [str(e).lower() for e in (d.get("exes") or [])]
        if exe and exe in exes:
            contains = str(d.get("title_contains") or "")
            if not contains or contains in title:
                return dict(d)
    return dict(profiles.builtin_data().get("wechat", {}))


def list_windows():
    """列出当前可见顶层窗口 [(hwnd, title, exe)]，供设置页选择要标记哪个窗口。"""
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    out = []

    def exe_of(pid):
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            return ""
        import os
        buf, size = ctypes.create_unicode_buffer(1024), ctypes.c_uint(1024)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        return os.path.basename(buf.value).lower() if ok else ""

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        if not title.value.strip():
            return True
        pid = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        out.append((hwnd, title.value, exe_of(pid.value)))
        return True

    u32.EnumWindows(cb, 0)
    return out


class ChooseWindowDialog(QDialog):
    """标记第一步：列出当前可见窗口，选一个 + 选标记界面（全屏覆盖 / 截图窗口）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("标记采集对象 · 选择窗口")
        pos = load_pos("choose_window")
        if pos:
            self.setGeometry(*pos)
        else:
            self.resize(560, 460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("选择要标记的聊天窗口（先打开它，保持可见）："))
        self.list = QListWidget()
        self._wins = list_windows()
        for _hwnd, title, exe in self._wins:
            self.list.addItem(f"{exe:18} {title[:48]}")
        lay.addWidget(self.list, 1)
        mode = QHBoxLayout()
        self.mode = QButtonGroup(self)
        rb1 = QRadioButton("全屏覆盖层框选")
        rb2 = QRadioButton("截图窗口框选")
        rb1.setChecked(True)
        self.mode.addButton(rb1, 0)
        self.mode.addButton(rb2, 1)
        mode.addWidget(rb1)
        mode.addWidget(rb2)
        lay.addLayout(mode)
        row = QHBoxLayout()
        ok = QPushButton("下一步")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)

    def chosen(self):
        idx = self.list.currentRow()
        if idx < 0 or idx >= len(self._wins):
            return None
        hwnd, title, exe = self._wins[idx]
        return hwnd, exe, title, self.mode.checkedId()

    def closeEvent(self, event):
        save_pos("choose_window", self.x(), self.y(), self.width(), self.height())
        super().closeEvent(event)


if __name__ == "__main__":
    import sys
    app = QApplication(sys.argv)
    wins = list_windows()
    print("可见窗口（前 10）：")
    for w in wins[:10]:
        print(f"  {w[0]} {w[2]:16} {w[1][:40]}")
    print("sample_rgb:", sample_rgb(np.full((20, 20, 3), 100, np.uint8), 10, 10))
