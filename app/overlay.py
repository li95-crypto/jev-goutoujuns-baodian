# -*- coding: utf-8 -*-
"""浅色置顶回复助手：回复建议和独立设置页。发送始终由用户确认。"""
import os
import re
import threading
from datetime import datetime
from math import isfinite
from types import SimpleNamespace

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QPushButton, QSizeGrip, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CardWidget, CheckBox, ComboBox, EditableComboBox, FluentIcon as FIF,
    HyperlinkButton, IndeterminateProgressBar, LineEdit, PasswordLineEdit, PlainTextEdit,
    PrimaryPushButton, PushButton, ScrollArea, SpinBox, SwitchButton, Theme, TransparentToolButton,
    setCustomStyleSheet, setFont, setTheme, setThemeColor,
)

from app import i18n, settings, profiles, markwin
from app.version import VERSION
from core import jev_client, llm, providers
from core.questions import CHOICE_LABELS
from core.recent import RECENT_MESSAGE_LIMIT
from app.i18n import LANGUAGES, T, bind

_LOG_LINES = 300
_MUTED = "#68776f"
_GREEN = "#18794e"
_RELATIONSHIPS = [
    ("恋人", "romantic partners"), ("朋友", "friends"), ("同事", "colleagues"),
    ("上级领导", "boss"), ("家人", "family"), ("自定义", None),
]
_JUDGE_MODES = [
    ("狗头军师 · 国内模型（默认）", "doghead"),
    ("Jev 原版 · OpenRouter（typesafe/jev-1.13）", "jev_openrouter"),
    ("Jev 原版 · TypeSafe 直连（jev-latest）", "jev_typesafe"),
]
_REPLY_LANGUAGES = [("中文", "zh"), ("English", "en")]


def _choice(answers, name):
    return T(CHOICE_LABELS[name].get((answers.get(name) or {}).get("choice"), "暂未判断"))


class _FitCombo(ComboBox):
    """长名字不撑开窄布局。按钮上按当前宽度省略；条目仍是全文，findText 靠它。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def setText(self, text):
        self._full = text or ""
        QPushButton.setText(self, self._elide(self._full))
        if self._full and self.text() != self._full:
            self.setToolTip(self._full)

    def setPlaceholderText(self, text):
        index = self.currentIndex()
        super().setPlaceholderText(text)
        # Fluent ComboBox 会连第 0 项一起覆盖；重译占位文案时保留当前会话。
        if index >= 0:
            self.setCurrentIndex(index)
            self.setText(self.itemText(index))

    def minimumSizeHint(self):
        hint = QPushButton.minimumSizeHint(self)
        return QSize(48, hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        shown = self._elide(self._full)
        if shown != self.text():
            QPushButton.setText(self, shown)
        if self._full and shown != self._full:
            self.setToolTip(self._full)

    def _elide(self, text):
        # 右侧箭头大约 28px。还没排上版时先按一个窄宽度省略，避免最小宽度被整句名字撑开。
        avail = self.width() - 36 if self.width() > 64 else 120
        return self.fontMetrics().elidedText(text, Qt.ElideRight, max(24, avail))


def _label(text="", size=14, color=None, bold=False, parent=None):
    label = BodyLabel(text, parent)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    setFont(label, size, QFont.DemiBold if bold else QFont.Normal)
    if color:
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(label, qss, qss)
    return label


def _tlabel(source, *args, **kwargs):
    return bind(_label("", *args, **kwargs), source)


def _tool(icon, title, callback, parent=None):
    button = TransparentToolButton(icon, parent)
    button.setFixedSize(32, 32)
    bind(button, title, "setToolTip")
    bind(button, title, "setAccessibleName")
    button.clicked.connect(callback)
    return button


class _Surface(CardWidget):
    def __init__(self, parent=None, accent=False):
        self.accent = accent
        super().__init__(parent)
        self.setBorderRadius(12)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def _normalBackgroundColor(self):
        return QColor("#edf7f0" if self.accent else "#ffffff")

    def _hoverBackgroundColor(self):
        return self._normalBackgroundColor()

    def _pressedBackgroundColor(self):
        return self._normalBackgroundColor()


class _Fetched(QObject):
    """取模型列表的后台线程 → 主线程：哪一组（SimpleNamespace）、取回来的模型 id、失败原因（成功是空串）。
    Qt 不让跨线程碰控件，信号是跨线程唯一干净的路。"""
    done = Signal(object, list, str)


class _TitleBar(QWidget):
    """只有标题栏可拖动，选择正文或按按钮不会意外移动窗口。"""
    def __init__(self, parent):
        super().__init__(parent)
        self._drag = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.window().pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag = None
        super().mouseReleaseEvent(event)


class _MainWindow(QWidget):
    """窗口大小变了就叫 Overlay 重新排布；断点没跨过时 _relayout 自己不做事，这里不用防抖。"""
    def __init__(self, relayout):
        super().__init__()
        self._relayout = relayout

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout(event.size().width(), event.size().height())


class _ReplyCard(_Surface):
    def __init__(self, owner, index, recommended=False, number=1, score=None, source=""):
        super().__init__(accent=recommended)
        self.owner = owner
        box = QVBoxLayout(self)
        self.box = box
        box.setSpacing(10)
        top = QHBoxLayout()
        title = lambda: T("推荐回复") if recommended else f"{T('备选')} {number}"
        top.addWidget(_tlabel(lambda: title() + (f" · {round(score * 100)}%" if score is not None else ""),
                             12, _GREEN if recommended else _MUTED, True))
        self.copyButton = _tool(FIF.COPY, "复制这条回复", lambda: owner._copy(index), self)
        self.copyButton.setFixedSize(24, 24)
        top.addWidget(self.copyButton)
        box.addLayout(top)
        if source:
            box.addWidget(_tlabel(lambda: T("来源：") + T(source), 11, _MUTED))
        self.text = _label(owner.cands[index], 15)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.text)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.fillButton = bind((PrimaryPushButton if recommended else PushButton)("", self), "填入")
        bind(self.fillButton, lambda: T("填入 {reply}").format(reply=title()), "setAccessibleName")
        self.fillButton.clicked.connect(lambda: owner._fill(index))
        bottom.addWidget(self.fillButton)
        box.addLayout(bottom)
        self.set_compact(owner._compact)

    def set_available(self, enabled):
        # 网页档案（fill_enabled=False）只留复制：填入按钮隐藏，复制照常
        self.fillButton.setVisible(getattr(self.owner, "_fill_enabled", True))
        self.fillButton.setEnabled(enabled and getattr(self.owner, "_fill_enabled", True))
        self.copyButton.setEnabled(enabled)

    def set_compact(self, compact):
        self.box.setContentsMargins(12, 8, 12, 8) if compact else self.box.setContentsMargins(16, 12, 16, 12)
        self.fillButton.setMinimumWidth(80 if compact else 100)


class Overlay:
    def __init__(self, on_fill, on_toggle_capture=None, on_target_change=None, result_of=None,
                 on_toggle_debug=None, on_language_changed=None, on_relationship_change=None,
                 on_capture_target=None):
        """result_of(会话名) → 那个会话上次的结果或 None；切着看别的会话时用它把旧结果放回来。
        on_target_change(会话名, 人名) → 用户在群里挑了回复对象。
        on_relationship_change(旧关系, 新关系) → 用户保存了新的关系，主进程据此按新关系重跑当前会话。
        on_toggle_debug(开不开) → 开关调试视图那个独立窗口。"""
        self.app = QApplication.instance() or QApplication([])
        setTheme(Theme.LIGHT)
        setThemeColor(_GREEN, save=False)
        self.on_fill = on_fill
        self.on_toggle_capture = on_toggle_capture
        self.on_target_change = on_target_change
        self.on_toggle_debug = on_toggle_debug
        self.on_language_changed = on_language_changed
        self.on_relationship_change = on_relationship_change
        self.on_capture_target = on_capture_target  # 切换采集对象 → 父进程重开采集子进程
        self.result_of = result_of
        self.cands = []
        self.cards = []
        self._fill_enabled = True  # 网页档案 False：只出候选+复制，不显示填入按钮
        self._busy = False
        self._current = False
        self._compact = None  # 断点模式：None 保证 _relayout 第一次调用必定生效
        self._pageLayouts = []
        self._hintLabels = []
        self.feeds = {}  # {会话名: [(who, name, text, timestamp)]}，换语言只重画说话人标签
        self._feed_entries = []
        self.counts = {}  # {会话名: 消息条数}
        self.hers = {}  # {会话名: 对方最近一句}
        self.targets = {}  # {会话名: ([发言人], 当前回复对象)}
        self._chat = ""  # 微信当前开着的会话
        self._shown = ""  # 界面上正在看的会话（浏览时和上面不一样）
        self.win = _MainWindow(self._relayout)
        self.win.setObjectName("assistantWindow")
        self.win.setWindowTitle(f"jev线上模型版 {VERSION}")
        self.win.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.win.setStyleSheet(
            "QWidget#assistantWindow { background: #f5f7f6; border: 1px solid #dce3de; border-radius: 14px; }"
        )
        self.win.setMinimumWidth(320)
        self.win.setMaximumWidth(640)
        outer = QVBoxLayout(self.win)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = _TitleBar(self.win)
        title = QHBoxLayout(header)
        title.setContentsMargins(18, 12, 10, 10)
        title.setSpacing(8)
        name = _label("Jev", 20, "#233c2f", True)
        name.setFixedWidth(40)
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        title.addWidget(name)
        self.subtitle = _label(f"线上模型版 · {VERSION}", 12, _MUTED)
        self.subtitle.setAttribute(Qt.WA_TransparentForMouseEvents)
        title.addWidget(self.subtitle, 1)
        self.captureSwitch = SwitchButton(header)
        bind(self.captureSwitch, "采集中", "setOnText")
        bind(self.captureSwitch, "已暂停", "setOffText")
        bind(self.captureSwitch, "开启或暂停采集", "setToolTip")
        bind(self.captureSwitch, "开启或暂停采集", "setAccessibleName")
        self.captureSwitch.setChecked(True)
        self.captureSwitch.checkedChanged.connect(self._capture_toggled)
        title.addWidget(self.captureSwitch)
        # V1.0.2：标题栏快捷切换采集对象（即时生效，不用进设置页）
        self.titleCaptureBox = ComboBox(header)
        self.titleCaptureBox.setMinimumWidth(0)
        self.titleCaptureBox.setMaximumWidth(110)
        bind(self.titleCaptureBox, "切换采集对象", "setToolTip")
        bind(self.titleCaptureBox, "切换采集对象", "setAccessibleName")
        self.titleCaptureBox.currentIndexChanged.connect(self._title_capture_changed)
        title.addWidget(self.titleCaptureBox)
        self.settingsButton = _tool(FIF.SETTING, "设置", self.open_settings, header)
        title.addWidget(self.settingsButton)
        title.addWidget(_tool(FIF.REMOVE, "最小化", self.win.showMinimized, header))
        title.addWidget(_tool(FIF.CLOSE, "关闭助手", self.win.close, header))
        outer.addWidget(header)
        self.updateBar = QWidget(self.win)
        update_row = QHBoxLayout(self.updateBar)
        update_row.setContentsMargins(18, 4, 8, 4)
        update_row.setSpacing(8)
        self.updateLabel = _label("", 12, _GREEN, True)
        update_row.addWidget(self.updateLabel, 1)
        self.updateLink = bind(HyperlinkButton("", "", self.updateBar), "去下载")
        self.updateLink.setFixedHeight(24)
        update_row.addWidget(self.updateLink)
        closeUpdate = TransparentToolButton(FIF.CLOSE, self.updateBar)
        closeUpdate.setFixedSize(20, 20)
        bind(closeUpdate, "关闭更新提示", "setToolTip")
        bind(closeUpdate, "关闭更新提示", "setAccessibleName")
        closeUpdate.clicked.connect(lambda: self.updateBar.hide())
        update_row.addWidget(closeUpdate)
        self.updateBar.setFixedHeight(32)
        self.updateBar.hide()
        outer.addWidget(self.updateBar)
        self.pages = QStackedWidget(self.win)
        outer.addWidget(self.pages, 1)
        self._build_home()
        self._build_settings()
        self._fill_title_capture()  # 标题栏采集对象下拉（即时切换）
        footer = QHBoxLayout()
        footer.setContentsMargins(20, 9, 8, 8)
        footer.addWidget(_tlabel(lambda: f"{T('仅填入输入框 · 发送由你确认')} · {VERSION}", 11, _MUTED), 1)
        grip = QSizeGrip(self.win)
        grip.setFixedSize(16, 16)
        footer.addWidget(grip, 0, Qt.AlignBottom)
        outer.addLayout(footer)
        screen = self.app.primaryScreen().availableGeometry()
        self.win.setMinimumHeight(min(360, screen.height() - 32))
        self.win.resize(min(440, screen.width() - 32), min(820, screen.height() - 48))
        self.win.move(screen.right() - self.win.width() - 20, screen.top() + 24)
        self._relayout(self.win.width(), self.win.height())  # resizeEvent 补不到构造时这一次
        self.set_status("等待新消息" if settings.has_key() else "需要配置模型",
                        "idle" if settings.has_key() else "warning")
        self.win.show()

    def _scroll_page(self):
        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setObjectName("pageContent")
        content.setStyleSheet("QWidget#pageContent { background: transparent; }")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 8, 20, 12)
        layout.setSpacing(14)
        scroll.setWidget(content)
        self.pages.addWidget(scroll)
        self._pageLayouts.append(layout)
        return scroll, layout

    def _relayout(self, w, h):
        """宽度跨过断点才重新摆布局（省事）；高度每次都重算，反正只是设个定高。"""
        compact = w < 400
        if compact != self._compact:
            self._compact = compact
            self._apply_compact(compact)
        self.feed.setFixedHeight(max(100, min(240, int(h * 0.25))))

    def _apply_compact(self, compact):
        """紧凑/常规两套间距和可见性；断点没变时不会被调用。"""
        self.subtitle.setVisible(not compact)
        bind(self.captureSwitch, lambda: "" if self._compact else T("采集中"), "setOnText")
        bind(self.captureSwitch, lambda: "" if self._compact else T("已暂停"), "setOffText")
        for label in self._hintLabels:
            label.setVisible(not compact)
        self.referenceNote.setVisible(bool(self.cands) and not compact)
        self._sync_model_fields()
        margins = (12, 8, 12, 12) if compact else (20, 8, 20, 12)
        for layout in self._pageLayouts:
            layout.setContentsMargins(*margins)
        for card in self.cards:
            card.set_compact(compact)

    def _build_home(self):
        self.home, body = self._scroll_page()
        heading = QHBoxLayout()
        heading.addWidget(_tlabel("回复建议", 23, "#24382d", True), 1)
        self.updated = _label("", 11, _MUTED)
        self.updated.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        heading.addWidget(self.updated)
        body.addLayout(heading)
        chat_row = QHBoxLayout()
        chat_row.setSpacing(8)
        prefix = _tlabel("当前会话", 12, _MUTED)
        prefix.setFixedWidth(56)
        chat_row.addWidget(prefix)
        self.chatBox = _FitCombo()
        bind(self.chatBox, "尚未识别到会话", "setPlaceholderText")
        bind(self.chatBox, "当前会话", "setAccessibleName")
        bind(self.chatBox, "聊天窗口切到哪个会话这里就跟到哪个；也可以自己选一个，只看它的记录和建议", "setToolTip")
        self.chatBox.currentIndexChanged.connect(self._on_chat_selected)
        chat_row.addWidget(self.chatBox, 1)
        self.chatFollow = _label("", 11, _MUTED)
        self.chatFollow.setFixedWidth(52)
        self.chatFollow.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        chat_row.addWidget(self.chatFollow)
        body.addLayout(chat_row)
        self.targetRow = QWidget()  # 只有开了「群聊指定回复对象」且这个会话是群聊才露出来
        target_row = QHBoxLayout(self.targetRow)
        target_row.setContentsMargins(0, 0, 0, 0)
        target_row.setSpacing(8)
        target_prefix = _tlabel("回复对象", 12, _MUTED)
        target_prefix.setFixedWidth(56)
        target_row.addWidget(target_prefix)
        self.targetBox = _FitCombo()
        bind(self.targetBox, "回复对象", "setAccessibleName")
        bind(self.targetBox, "三条候选都按这个人来写；不选就跟着最近说话的那位", "setToolTip")
        self.targetBox.currentIndexChanged.connect(self._on_target_selected)
        target_row.addWidget(self.targetBox, 1)
        self.atCheck = bind(CheckBox(""), "填入时带 @")
        self.atCheck.setChecked(True)
        bind(self.atCheck, "填入时在开头加「@名字 」。只是普通文字，不会变成真正的 @", "setToolTip")
        target_row.addWidget(self.atCheck)
        self.targetRow.hide()
        body.addWidget(self.targetRow)
        self.status = _label("", 12, _MUTED)
        body.addWidget(self.status)
        self.progress = IndeterminateProgressBar()
        self.progress.setFixedHeight(3)
        self.progress.hide()
        body.addWidget(self.progress)
        self.context = QWidget()
        context_box = QVBoxLayout(self.context)
        context_box.setContentsMargins(0, 0, 0, 0)
        context_box.setSpacing(5)
        context_box.addWidget(_tlabel("对话前五轮", 11, _MUTED))
        self.recentDialogue = PlainTextEdit()
        self.recentDialogue.setReadOnly(True)
        self.recentDialogue.setFixedHeight(132)
        bind(self.recentDialogue, "判断与起草都会结合最近的对话前五轮（最多 10 条，含我和对方）。", "setToolTip")
        context_box.addWidget(self.recentDialogue)
        self.context.hide()
        body.addWidget(self.context)

        self.insight = _Surface()
        insight_box = QVBoxLayout(self.insight)
        insight_box.setContentsMargins(14, 12, 14, 12)
        insight_box.setSpacing(7)
        row = QHBoxLayout()
        self.insightTitle = _tlabel("对话参考", 12, _MUTED)
        row.addWidget(self.insightTitle, 1)
        self.tension = _label("", 11)
        self.tension.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.tension)
        insight_box.addLayout(row)
        self.summary = _label("", 14, "#304c3c", True)
        insight_box.addWidget(self.summary)
        self.topic = _label("", 12, "#42574a")
        self.topic.setWordWrap(True)
        insight_box.addWidget(self.topic)
        self.intent = _label("", 12, _MUTED)
        insight_box.addWidget(self.intent)
        self.replySource = _label("", 11, _GREEN, True)
        insight_box.addWidget(self.replySource)
        self.strategy = _label("", 12, _MUTED)
        insight_box.addWidget(self.strategy)
        bind(self.insight, "根据当前聊天片段推测，可能理解有偏差。紧张度为 0–9 的参考评分。", "setToolTip")
        self.insight.hide()
        body.addWidget(self.insight)

        self.empty = _Surface()
        empty_box = QVBoxLayout(self.empty)
        empty_box.setContentsMargins(24, 36, 24, 36)
        empty_box.setSpacing(14)
        symbol = _label("…", 30, _GREEN, True)
        symbol.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(symbol)
        self.emptyTitle = _tlabel("等待对方的新消息", 17, "#304c3c", True)
        self.emptyTitle.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(self.emptyTitle)
        self.emptyHint = _tlabel("保持聊天窗口打开。\n收到新消息后，回复建议会出现在这里。", 13, _MUTED)
        self.emptyHint.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(self.emptyHint)
        self.setupButton = bind(PrimaryPushButton(""), "前往设置")
        self.setupButton.clicked.connect(self.open_settings)
        self.setupButton.setVisible(not settings.has_key())
        empty_box.addWidget(self.setupButton, 0, Qt.AlignHCenter)
        if not settings.has_key():
            bind(self.emptyTitle, "先设置，再开始", "setText")
            bind(self.emptyHint, "配置模型和关系背景，\n让建议更贴近你们的对话。", "setText")
        body.addWidget(self.empty)
        self.replyBox = QVBoxLayout()
        self.replyBox.setSpacing(10)
        body.addLayout(self.replyBox)
        self.referenceNote = _tlabel("AI 建议仅供参考，按你的语气调整后再发送。", 11, _MUTED)
        self.referenceNote.hide()
        body.addWidget(self.referenceNote)

        self.historyButton = bind(PushButton(FIF.HISTORY, ""), "聊天记录")
        self.historyButton.clicked.connect(self._toggle_history)
        bind(self.historyButton, "展开或收起聊天记录", "setAccessibleName")
        body.addWidget(self.historyButton)
        self.feed = PlainTextEdit()
        self.feed.setReadOnly(True)
        bind(self.feed, "识别到的聊天内容会显示在这里", "setPlaceholderText")
        self.feed.setMaximumBlockCount(_LOG_LINES)
        self.feed.setFixedHeight(160)
        self.feed.hide()
        body.addWidget(self.feed)
        self._history_title()
        body.addStretch(1)

    def _build_settings(self):
        self.settingsPage, body = self._scroll_page()
        heading = QHBoxLayout()
        heading.addWidget(_tool(FIF.RETURN, "返回回复建议", self._back_home))
        heading.addWidget(_tlabel("设置", 23, "#24382d", True), 1)
        body.addLayout(heading)

        language = _Surface()
        box = QVBoxLayout(language)
        box.setContentsMargins(16, 16, 16, 18)
        box.setSpacing(12)
        language_label = _tlabel("界面语言 / Language", 16, "#304c3c", True)
        box.addWidget(language_label)
        self.languageBox = ComboBox()
        self.languageBox.setMinimumWidth(0)
        self.languageBox.addItems([T(name) for name, code in LANGUAGES])
        bind(self.languageBox, "界面语言 / Language", "setAccessibleName")
        language_label.setBuddy(self.languageBox)
        self.languageBox.currentIndexChanged.connect(self._language_changed)
        box.addWidget(self.languageBox)
        self.languageHint = _label("", 12, _MUTED)
        box.addWidget(self.languageHint)
        self.languageOverrideHint = _tlabel("本次选择立即生效；下次启动仍优先使用 JEVCHAT_LANG 指定的语言。", 12, _MUTED)
        box.addWidget(self.languageOverrideHint)
        body.addWidget(language)

        body.addWidget(_tlabel("调整关系背景，配置判断和起草用的两个模型。", 13, _MUTED))
        preference = _Surface()
        box = QVBoxLayout(preference)
        box.setContentsMargins(16, 16, 16, 18)
        box.setSpacing(12)
        # V1.0.2：采集对象自选（微信 / QQ / 钉钉 / 网页版…）
        box.addWidget(_tlabel("采集对象", 16, "#304c3c", True))
        cap_row = QHBoxLayout()
        cap_row.setSpacing(8)
        self.captureBox = ComboBox()
        self.captureBox.addItems([])  # 占位，_load_settings 里按档案填充
        bind(self.captureBox, "采集对象", "setAccessibleName")
        cap_row.addWidget(self.captureBox, 1)
        self.markButton = bind(PushButton(""), "标记新对象")
        self.markButton.clicked.connect(self._mark_capture)
        self.captureBox.currentIndexChanged.connect(self._on_capture_changed)
        cap_row.addWidget(self.markButton)
        box.addLayout(cap_row)
        self.captureHint = _label("", 12, _MUTED)
        box.addWidget(self.captureHint)
        box.addWidget(self._hint(
            "默认微信，开箱即用；要采其它客户端或网页（QQ / 钉钉 / 抖音私信等），点「标记新对象」自己框选。"
            "标记仿调试视图：先按识别框（绿=我/蓝=对方）定位，再框选消息区、点我方/对方气泡取色，已画的框可拖动/缩放。"
            "网页版只出候选、不自动填入（点复制手动粘贴）。"
        ))
        box.addWidget(_tlabel("回复偏好", 16, "#304c3c", True))
        relation_label = _tlabel("你们的关系", 13)
        box.addWidget(relation_label)
        self.relationshipBox = ComboBox()
        self.relationshipBox.setMinimumWidth(0)
        self.relationshipBox.addItems([T(name) for name, value in _RELATIONSHIPS])
        bind(self.relationshipBox, "你们的关系", "setAccessibleName")
        relation_label.setBuddy(self.relationshipBox)
        box.addWidget(self.relationshipBox)
        self.relEdit = LineEdit()
        bind(self.relEdit, "例如：刚认识的朋友，正在慢慢熟悉", "setPlaceholderText")
        bind(self.relEdit, "自定义关系背景", "setAccessibleName")
        box.addWidget(self.relEdit)
        self.relationshipBox.currentIndexChanged.connect(
            lambda index: self.relEdit.setVisible(_RELATIONSHIPS[index][1] is None)
        )
        box.addWidget(self._hint("帮助助手把握称呼、语气和回应分寸。"))
        style_label = _tlabel("说话风格（可选）", 13)
        box.addWidget(style_label)
        self.styleEdit = LineEdit()
        bind(self.styleEdit, "例如：话少、不用标点、偶尔用 doge、不说客套话", "setPlaceholderText")
        bind(self.styleEdit, "说话风格", "setAccessibleName")
        style_label.setBuddy(self.styleEdit)
        box.addWidget(self.styleEdit)
        box.addWidget(self._hint("候选本来就照着你最近发的消息模仿；这里可以再补一句你自己的口吻。"))
        reply_lang_label = _tlabel("回复语言", 13)
        box.addWidget(reply_lang_label)
        self.replyLanguageBox = ComboBox()
        self.replyLanguageBox.setMinimumWidth(0)
        self.replyLanguageBox.addItems([T(name) for name, _ in _REPLY_LANGUAGES])
        bind(self.replyLanguageBox, "回复语言", "setAccessibleName")
        reply_lang_label.setBuddy(self.replyLanguageBox)
        box.addWidget(self.replyLanguageBox)
        box.addWidget(self._hint("三条候选回复使用的语言；只影响回复内容，不影响界面语言。"))
        context_label = _tlabel("参考上下文", 13)
        box.addWidget(context_label)
        self.contextBox = SpinBox()
        self.contextBox.setRange(3, 30)
        bind(self.contextBox, "参考的最近消息条数", "setAccessibleName")
        context_label.setBuddy(self.contextBox)
        box.addWidget(self.contextBox)
        box.addWidget(self._hint(
            "生成和判断时看最近这么多条消息。太少会丢上下文，太多会稀释重点，建议 6–12。"
        ))
        target_row = QHBoxLayout()
        target_row.addWidget(_tlabel("群聊指定回复对象", 13), 1)
        self.targetSwitch = SwitchButton()
        bind(self.targetSwitch, "开", "setOnText")
        bind(self.targetSwitch, "关", "setOffText")
        bind(self.targetSwitch, "群聊指定回复对象", "setAccessibleName")
        target_row.addWidget(self.targetSwitch)
        box.addLayout(target_row)
        box.addWidget(self._hint(
            "开了以后群聊里可以选回复给谁，候选会针对 TA 写，填入时可带 @。关了就正常回复。"
        ))
        update_row = QHBoxLayout()
        update_row.addWidget(_tlabel("启动时检查更新", 13), 1)
        self.updateSwitch = SwitchButton()
        bind(self.updateSwitch, "开", "setOnText")
        bind(self.updateSwitch, "关", "setOffText")
        bind(self.updateSwitch, "启动时检查更新", "setAccessibleName")
        update_row.addWidget(self.updateSwitch)
        box.addLayout(update_row)
        repo_row = QHBoxLayout()
        repo_row.setContentsMargins(0, 0, 0, 0)
        repo_row.setSpacing(8)
        repo_row.addWidget(_tlabel("GitHub 地址库", 13), 0)
        self.githubRepoEdit = LineEdit()
        bind(self.githubRepoEdit, settings.github_repo(), "setPlaceholderText")
        bind(self.githubRepoEdit, "GitHub 地址库", "setAccessibleName")
        repo_row.addWidget(self.githubRepoEdit, 1)
        box.addLayout(repo_row)
        box.addWidget(self._hint(
            "打开「启动时检查更新」必须先填 GitHub 地址库（如 https://github.com/owner/repo），"
            "只查最新版本号，不发送任何数据；默认关闭，国内访问 GitHub 慢可保持关闭。"
        ))
        # V1.0.1：本地对话记录 + 周期蒸馏总结
        chatlog_row = QHBoxLayout()
        chatlog_row.addWidget(_tlabel("记录本地对话并蒸馏总结", 13), 1)
        self.chatlogSwitch = SwitchButton()
        bind(self.chatlogSwitch, "开", "setOnText")
        bind(self.chatlogSwitch, "关", "setOffText")
        bind(self.chatlogSwitch, "记录本地对话并蒸馏总结", "setAccessibleName")
        chatlog_row.addWidget(self.chatlogSwitch)
        box.addLayout(chatlog_row)
        box.addWidget(self._hint(
            "开：把「我」发出的消息只存本机 data/chatlog.db；每次启动软件后后台用起草模型把这段时间"
            "我说的话整理成精炼总结，绝不上传。关（默认）：不记录、不蒸馏。"
        ))
        self.distillRow = QWidget()
        dist = QHBoxLayout(self.distillRow)
        dist.setContentsMargins(0, 0, 0, 0)
        dist.setSpacing(8)
        dist.addWidget(_tlabel("蒸馏周期", 13), 0)
        self.distillBox = ComboBox()
        self.distillBox.addItems(["每天", "每周", "每月"])
        bind(self.distillBox, "蒸馏周期", "setAccessibleName")
        dist.addWidget(self.distillBox, 1)
        box.addWidget(self.distillRow)
        box.addWidget(self._hint(
            "选择每天 / 每周 / 每月：软件启动后后台自动整理该周期的对话总结；同一周期只整理一次，重复打开不会重写。"
        ))
        self.chatlogSwitch.checkedChanged.connect(self._update_distill_visibility)
        debug_row = QHBoxLayout()
        debug_row.addWidget(_tlabel("调试视图", 13), 1)
        self.debugSwitch = SwitchButton()
        bind(self.debugSwitch, "开", "setOnText")
        bind(self.debugSwitch, "关", "setOffText")
        bind(self.debugSwitch, "调试视图", "setAccessibleName")
        self.debugSwitch.checkedChanged.connect(self._debug_toggled)  # 这个开关立刻生效，不等「保存设置」
        debug_row.addWidget(self.debugSwitch)
        box.addLayout(debug_row)
        box.addWidget(self._hint(
            "另开一个窗口实时显示截到的画面和识别框：绿 = 我、蓝 = 对方、灰 = 过滤掉的灰字、"
            "红 = 当成图片丢掉、黄 = 小字丢掉。只在内存里画，不存图。"
        ))
        body.addWidget(preference)

        models = _Surface()
        box = QVBoxLayout(models)
        box.setContentsMargins(16, 16, 16, 18)
        box.setSpacing(12)
        box.addWidget(_tlabel("模型", 16, "#304c3c", True))
        self._fetched = _Fetched()
        self._fetched.done.connect(self._models_fetched)
        mode_label = _tlabel("判断来源", 13)
        box.addWidget(mode_label)
        self.judgeModeBox = ComboBox()
        self.judgeModeBox.setMinimumWidth(0)
        self.judgeModeBox.addItems([T(name) for name, _ in _JUDGE_MODES])
        bind(self.judgeModeBox, "判断来源", "setAccessibleName")
        mode_label.setBuddy(self.judgeModeBox)
        box.addWidget(self.judgeModeBox)
        self.judgeModeHint = _label("", 12, _MUTED)
        box.addWidget(self.judgeModeHint)

        self.draft = self._model_group(box, "起草 · 语言模型（默认与判断同一个）", "draft",
                                       providers.DRAFT_PROVIDERS)
        box.addWidget(self._hint(
            "默认判断和起草共用这一组来源、模型和密钥（推荐 DeepSeek 官网直连，国内快）。"
            "OpenAI / Anthropic / Gemini 三种协议走各自官方 SDK。"
        ))
        box.addWidget(self._hint(
            "WorkBuddy（本机 dsh 插件，仅测试使用）：需要本机安装 DSH 和 dsh-connect-workbuddy 插件、"
            "并且 WorkBuddy 已登录打开才会生效；否则请用其它在线来源。"
        ))
        self.separateJudgeWidget = QWidget()
        separate_row = QHBoxLayout(self.separateJudgeWidget)
        separate_row.setContentsMargins(0, 0, 0, 0)
        separate_row.addWidget(_tlabel("判断使用独立模型", 13), 1)
        self.separateJudgeSwitch = SwitchButton()
        bind(self.separateJudgeSwitch, "开", "setOnText")
        bind(self.separateJudgeSwitch, "关", "setOffText")
        bind(self.separateJudgeSwitch, "判断使用独立模型", "setAccessibleName")
        self.separateJudgeSwitch.checkedChanged.connect(lambda _: self._update_model_visibility())
        separate_row.addWidget(self.separateJudgeSwitch)
        box.addWidget(self.separateJudgeWidget)
        box.addWidget(self._hint(
            "关（默认）：狗头军师判断和起草用同一个模型、同一把密钥。"
            "开：可以为判断单独选来源、模型和 JUDGE_API_KEY。"
        ))
        self.judge = self._model_group(box, "判断 · 狗头军师（独立模型）", "judge",
                                       providers.DRAFT_PROVIDERS)
        self.jev = self._model_group(box, "判断 · Jev（原版保留）", "jev", providers.JEV_PROVIDERS)
        box.addWidget(self._hint(
            "Jev 原版路线保留：7 道题 + best_reply 校准概率排序，需要 OpenRouter 或 TypeSafe 的 key；"
            "仅在判断来源选 Jev 时必填。"
        ))
        self.judgeModeBox.currentIndexChanged.connect(self._on_judge_mode_changed)
        think_row = QHBoxLayout()
        think_row.addWidget(_tlabel("起草时开启思考模式", 13), 1)
        self.thinkingSwitch = SwitchButton()
        bind(self.thinkingSwitch, "开", "setOnText")
        bind(self.thinkingSwitch, "关", "setOffText")
        bind(self.thinkingSwitch, "起草时开启思考模式", "setAccessibleName")
        think_row.addWidget(self.thinkingSwitch)
        box.addLayout(think_row)
        box.addWidget(self._hint(
            lambda: T("关：秒回，够用。开：模型先想再写，更斟酌但慢好几倍、贵一些。只有 {providers} 认这个开关。")
            .format(providers=" / ".join(providers.THINKING))
        ))
        body.addWidget(models)
        self.settingsFeedback = _label("", 13, _GREEN)
        self.settingsFeedback.hide()
        body.addWidget(self.settingsFeedback)
        actions = QHBoxLayout()
        back = bind(PushButton(""), "返回")
        back.clicked.connect(self._back_home)
        actions.addWidget(back)
        actions.addStretch(1)
        self.saveButton = bind(PrimaryPushButton(""), "保存设置")
        self.saveButton.clicked.connect(self._save)
        actions.addWidget(self.saveButton)
        body.addLayout(actions)
        body.addWidget(self._hint("保存后用于下一次生成的回复。"))
        body.addStretch(1)
        self._load_settings()

    def _hint(self, text):
        """设置页字段下面的灰字说明：记下来，紧凑模式一起隐藏。"""
        label = _tlabel(text, 12, _MUTED)
        self._hintLabels.append(label)
        return label

    def _update_distill_visibility(self, _checked=None):
        """蒸馏周期选择只在「记录本地对话」开关打开时出现。"""
        if hasattr(self, "distillRow") and hasattr(self, "chatlogSwitch"):
            self.distillRow.setVisible(self.chatlogSwitch.isChecked())

    # ---------- V1.0.2：采集对象自选 ----------
    def _fill_title_capture(self, selected=None):
        """标题栏下拉填充档案，选中当前档案。"""
        self._title_keys = []
        self.titleCaptureBox.blockSignals(True)
        self.titleCaptureBox.clear()
        for d in profiles.list_all():
            self._title_keys.append(d["key"])
            self.titleCaptureBox.addItem(d.get("name") or d["key"])
        key = selected or settings.capture_profile()
        if key in self._title_keys:
            self.titleCaptureBox.setCurrentIndex(self._title_keys.index(key))
        self.titleCaptureBox.blockSignals(False)

    def set_capture_fill_enabled(self, on: bool):
        """父进程按当前采集档案通知：网页版 False → 隐藏填入按钮，只留复制。"""
        self._fill_enabled = bool(on)
        for card in self.cards:
            card.set_available(getattr(self, "_current", False) and not self._busy)

    def _title_capture_changed(self, _index=0):
        if not hasattr(self, "_title_keys") or self._title_keys is None:
            return
        key = self._title_keys[self.titleCaptureBox.currentIndex()] if self.titleCaptureBox.currentIndex() >= 0 else None
        if not key or key == settings.capture_profile():
            return
        try:
            settings.save(capture_profile_text=key)  # 单项持久化，别丢其它设置
        except Exception:
            pass
        if hasattr(self, "captureBox") and key in getattr(self, "_capture_keys", []):
            self.captureBox.blockSignals(True)
            self.captureBox.setCurrentIndex(self._capture_keys.index(key))
            self.captureBox.blockSignals(False)
            self._update_capture_hint()
        if self.on_capture_target:
            self.on_capture_target(key)  # 即时切换采集对象

    def _fill_capture_box(self, selected=None):
        """下拉填充所有采集档案；selected 是上次选中的 key。"""
        self._capture_keys = []
        self.captureBox.clear()
        for d in profiles.list_all():
            self._capture_keys.append(d["key"])
            label = d.get("name") or d["key"]
            if not d.get("marked"):
                label += "（未标记）"
            self.captureBox.addItem(label)
        key = selected or settings.capture_profile()
        if key in self._capture_keys:
            self.captureBox.setCurrentIndex(self._capture_keys.index(key))
        self._update_capture_hint()

    def _selected_capture_key(self):
        idx = self.captureBox.currentIndex()
        return self._capture_keys[idx] if 0 <= idx < len(self._capture_keys) else "wechat"

    def _update_capture_hint(self):
        if not hasattr(self, "captureHint"):
            return
        key = self._selected_capture_key()
        data = profiles.load(key) or {}
        web = bool(data.get("web") or (not data.get("fill_enabled", True)))
        bits = []
        if not data.get("marked"):
            bits.append("未标记：用的是内置初始颜色，建议点「标记新对象」教它认你的窗口")
        else:
            bits.append("已标记：按你框选的消息区和取色采")
        if web:
            bits.append("网页版：只出候选 + 手动复制，不自动填入")
        if len(self._capture_keys) == 0:
            bits.append("没有档案，点「标记新对象」新建一个")
        bind(self.captureHint, " · ".join(bits))

    def _on_capture_changed(self, _index=0):
        self._update_capture_hint()
        # 切换采集对象不自动重开采集：等保存设置后由父进程统一切换，避免半途换窗口
        self._settings_feedback("采集对象已选，点「保存设置」后生效（会重开采集）。")

    def _mark_capture(self):
        """仿调试视图的标记流程：选窗口 → 选全屏/截图界面 → 框选取色 → 存档案。"""
        try:
            dlg = markwin.ChooseWindowDialog(self.win)
            if dlg.exec() != QDialog.Accepted:
                return
            chosen = dlg.chosen()
            if not chosen:
                self._settings_feedback("请先选中一个窗口。", error=True)
                return
            hwnd, exe, title, mode = chosen
            base = markwin.pick_target(exe, title)
            key = base.get("key") or "custom"
            # 给新对象一个基于进程名的默认 key，避免覆盖内置档案
            if not base.get("marked") or key in ("wechat", "kakaotalk"):
                label = re.sub(r"[^a-zA-Z0-9]+", "_", exe or "custom").strip("_") or "custom"
                key = f"{label}_{datetime.now().strftime('%m%d%H%M')}"
                base["key"] = key
                base["name"] = (title[:18] or exe or "自定义") + "（自定义）"
                base["exes"] = [exe] if exe else []
                base["title_contains"] = ""
                base["title_not"] = []
                base["web"] = any(b in exe for b in ("chrome", "msedge", "brave", "liebao", "qqbrowser"))
                base["fill_enabled"] = not base["web"]
            def on_saved(data):
                self._fill_capture_box(data.get("key"))
                self._fill_title_capture(data.get("key"))
                self._settings_feedback("已保存采集对象「%s」，点「保存设置」后生效。" % data.get("name"))
            if mode == 1:  # 截图窗口
                win = markwin.MarkDialog(hwnd, exe, title, base, on_saved=on_saved)
            else:  # 全屏覆盖
                win = markwin.MarkOverlay(hwnd, exe, title, base, on_saved=on_saved)
            win.show()
        except Exception as e:
            self._settings_feedback("标记失败：" + " ".join(str(e).split())[:120], error=True)

    def clear_chat(self, title):
        """关闭采集：清掉这个会话的对话记录、最近五轮、候选与缓存，下次打开从干净状态开始。"""
        self.feeds.pop(title, None)
        self.hers.pop(title, None)
        self.counts.pop(title, None)
        if getattr(self, "_shown", None) == title:
            self.feed.clear()
            self._feed_entries = []
            if hasattr(self, "recentDialogue"):
                self.recentDialogue.clear()
            self.context.hide()
        self.show_cached(None)
        self._history_title()

    def _model_group(self, box, title, kind, table):
        """一组「来源 / 密钥 / 模型」控件：起草、独立判断（狗头军师）、原版 Jev 各一份。

        每组放进自己的 QWidget 容器，设置页按判断方式和「使用独立模型」开关整体显隐。
        """
        title_map = {"jev": "Jev", "judge": "独立判断", "draft": "起草"}
        group = SimpleNamespace(kind=kind, table=table, ids=list(table),
                                keyTitle=title_map.get(kind, kind),
                                container=QWidget())
        inner = QVBoxLayout(group.container)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(12)
        box.addWidget(group.container)

        def stored_key():
            if kind == "jev":
                return settings.jev_key()
            if kind == "judge":
                return settings.judge_key_raw()
            return settings.llm_key()

        group.stored_key = stored_key
        heading = QHBoxLayout()
        heading.addWidget(_tlabel(title, 14, "#304c3c", True), 1)
        group.keyState = _label("", 12, _GREEN)
        group.keyState.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        heading.addWidget(group.keyState)
        inner.addLayout(heading)
        source_label = _tlabel("来源", 13)
        inner.addWidget(source_label)
        group.providerBox = ComboBox()
        group.providerBox.setMinimumWidth(0)  # 选项文字长短不一，别让它撑开设置页
        group.providerBox.addItems([table[i].name for i in group.ids])
        bind(group.providerBox, lambda: f"{T(title)} · {T('来源')}", "setAccessibleName")
        source_label.setBuddy(group.providerBox)
        inner.addWidget(group.providerBox)
        if kind in ("draft", "judge"):  # 只有自定义来源要自己填地址，别的来源这一行藏着
            group.baseLabel = _label("Base URL", 13)
            inner.addWidget(group.baseLabel)
            group.baseEdit = LineEdit()
            bind(group.baseEdit, "https://你的服务/v1", "setPlaceholderText")
            bind(group.baseEdit, "自定义来源 Base URL", "setAccessibleName")
            group.baseLabel.setBuddy(group.baseEdit)
            inner.addWidget(group.baseEdit)
        key_label = _tlabel("密钥", 13)
        inner.addWidget(key_label)
        group.keyLabel = key_label
        group.keyEdit = PasswordLineEdit()
        bind(group.keyEdit, lambda: f"{T(title)} · {T('密钥')}", "setAccessibleName")
        key_label.setBuddy(group.keyEdit)
        group.keyEdit.returnPressed.connect(self._save)
        inner.addWidget(group.keyEdit)
        if kind == "jev":
            key_hint = "OpenRouter 的 key 或 TypeSafe 的 key，看上面选的来源。"
        elif kind == "judge":
            key_hint = "独立判断模型的 key（存为 JUDGE_API_KEY）；只在打开「判断使用独立模型」时使用。"
        else:
            key_hint = "上面选哪家就填哪家的 key；换来源重填一次，只存这一把。默认判断也共用它。"
        inner.addWidget(self._hint(key_hint))
        model_label = _tlabel("模型", 13)
        inner.addWidget(model_label)
        row = QHBoxLayout()
        row.setSpacing(8)
        group.modelBox = EditableComboBox()  # 能选也能手打，接口新出的模型不用等我改代码
        group.modelBox.setMinimumWidth(0)
        bind(group.modelBox, lambda: f"{T(title)} · {T('模型')}", "setAccessibleName")
        model_label.setBuddy(group.modelBox)
        row.addWidget(group.modelBox, 1)
        group.fetchButton = bind(PushButton(""), "获取模型")
        bind(group.fetchButton, lambda: f"{T(title)} · {T('获取模型')}", "setAccessibleName")
        group.fetchButton.clicked.connect(lambda: self._fetch_models(group))
        row.addWidget(group.fetchButton)
        inner.addLayout(row)
        group.status = _label("", 12, _MUTED)
        inner.addWidget(group.status)
        group.providerBox.currentIndexChanged.connect(lambda _: self._provider_changed(group))
        return group

    @staticmethod
    def _provider_of(group):
        return group.ids[max(0, group.providerBox.currentIndex())]

    @staticmethod
    def _saved_provider_of(group):
        if group.kind == "jev":
            return settings.jev_provider()
        if group.kind == "judge":
            return settings.judge_provider()
        return settings.draft_provider()

    @staticmethod
    def _saved_model_of(group):
        if group.kind == "jev":
            return settings.jev_model()
        if group.kind == "judge":
            return settings.judge_model()
        return settings.draft_model()

    def _judge_mode(self):
        return _JUDGE_MODES[max(0, self.judgeModeBox.currentIndex())][1]

    def _update_model_visibility(self):
        """按「判断来源」和「判断使用独立模型」显示相应模型组。构造期间控件未齐时直接返回。"""
        for name in ("judgeModeBox", "separateJudgeSwitch", "draft", "judge", "jev", "judgeModeHint"):
            if not hasattr(self, name):
                return
        mode = self._judge_mode()
        dog = mode == "doghead"
        self.separateJudgeWidget.setVisible(dog)
        self.jev.container.setVisible(not dog)
        self.judge.container.setVisible(dog and self.separateJudgeSwitch.isChecked())
        bind(self.judgeModeHint, lambda: T(
            "狗头军师判断：默认与起草用同一个国内模型；可打开下方开关单独选判断模型。"
            if dog else
            "Jev 原版判断 + 排序：需要填写 Jev 的密钥；起草仍用上面的模型。"))

    def _on_judge_mode_changed(self, _index=0):
        """判断来源选到某个 Jev 原版模型时，同步下面 Jev 组的来源下拉。"""
        mode = self._judge_mode()
        if mode in ("jev_openrouter", "jev_typesafe") and hasattr(self, "jev"):
            provider = "typesafe" if mode == "jev_typesafe" else "openrouter"
            group = self.jev
            if self._provider_of(group) != provider:
                group.providerBox.blockSignals(True)
                group.providerBox.setCurrentIndex(group.ids.index(provider))
                group.providerBox.blockSignals(False)
                self._provider_changed(group, sync_mode=False)
        self._update_model_visibility()

    def _provider_changed(self, group, sync_mode=True):
        """换来源：模型框回到这家该有的值（存的就是这家才用存的，否则用它的默认），状态清掉。"""
        provider = self._provider_of(group)
        saved = self._saved_provider_of(group)
        stored = self._saved_model_of(group)
        group.modelBox.clear()
        group.modelBox.setText(stored if provider == saved else group.table[provider].default)
        bind(group.status, "", "setText")
        if group.kind == "jev" and sync_mode and self._judge_mode() in ("jev_openrouter", "jev_typesafe"):
            # 在 Jev 组里换来源时，上方「判断来源」也跟着切到对应 Jev 模型
            target = "jev_typesafe" if provider == "typesafe" else "jev_openrouter"
            index = next((i for i, (_, value) in enumerate(_JUDGE_MODES) if value == target), 0)
            if index != self.judgeModeBox.currentIndex():
                self.judgeModeBox.blockSignals(True)
                self.judgeModeBox.setCurrentIndex(index)
                self.judgeModeBox.blockSignals(False)
        self._sync_model_fields()

    def _sync_model_fields(self):
        """两组共用：密钥已配置/未配置、占位文案、自定义 Base URL 行的显隐，
        外加紧凑模式下把来源按钮上的文字省略——ComboBox 是 QPushButton，
        minimumSizeHint 按整段文字算，不会自动换行/省略，长名字会把设置页撑宽。"""
        for group in (self.jev, self.judge, self.draft):
            provider = self._provider_of(group)
            name = group.table[provider].name
            is_wb = provider == "workbuddy" and group.kind in ("draft", "judge")
            if is_wb:
                try:
                    from core.workbuddy_bridge import available as wb_available
                    configured = bool(wb_available())
                except Exception:
                    configured = False
            else:
                configured = bool(group.stored_key())
            bind(group.keyState, "已配置" if configured else "未配置")
            # WorkBuddy 走本机桥、不需要密钥：连标签带输入框整行隐藏（V1.0.1）
            group.keyLabel.setVisible(not is_wb)
            group.keyEdit.setVisible(not is_wb)
            if is_wb:
                bind(group.keyEdit, "无需填写（使用本机 WorkBuddy 桥）" if configured
                     else "先运行 tools/workbuddy_bridge.mjs", "setPlaceholderText")
            else:
                bind(group.keyEdit, "已配置，留空保留" if configured else
                     lambda name=name: T("输入 {name} API 密钥").format(name=name), "setPlaceholderText")
            if self._compact:
                name = group.providerBox.fontMetrics().elidedText(name, Qt.ElideRight, 180)
            group.providerBox.setText(name)
            if group.kind in ("draft", "judge"):
                custom = provider in providers.CUSTOM
                group.baseLabel.setVisible(custom)
                group.baseEdit.setVisible(custom)
        self._update_model_visibility()

    def _fetch_models(self, group):
        """「获取模型」：拿填的 key（没填就拿存的）去问接口，网络调用丢后台线程。"""
        provider = self._provider_of(group)
        custom = group.kind in ("draft", "judge") and provider in providers.CUSTOM
        is_wb = provider == "workbuddy" and group.kind in ("draft", "judge")
        base = group.baseEdit.text().strip() if custom else None
        key = group.keyEdit.text().strip() or group.stored_key()
        if not is_wb and not key:
            bind(group.status, "先填密钥", "setText")
            return
        if custom and not base:
            bind(group.status, "先填 Base URL", "setText")
            return
        bind(group.status, "获取中…", "setText")
        group.fetchButton.setEnabled(False)
        threading.Thread(target=lambda: self._list_models(group, provider, key, base),
                         daemon=True).start()

    def _list_models(self, group, provider, key, base):
        """后台线程：判断走 jev_client，起草按协议走 llm；失败把原因一起送回主线程。"""
        try:
            if group.kind == "jev":
                models = jev_client.list_models(provider, key)
            else:
                spec = providers.DRAFT_PROVIDERS[provider]
                models = llm.list_models(spec.protocol, base or spec.base, key, headers=spec.headers)
                if spec.keep:  # 目录里混了别的协议时，只留这条路打得通的
                    models = [m for m in models if spec.keep(m)]
            reason = "" if models else "这个来源没返回任何模型"
        except Exception as exc:  # 线程里漏异常会静默吞掉，按钮就永远停在禁用态
            models, reason = [], str(exc)[:120]
        self._fetched.done.emit(group, models, reason)

    def _models_fetched(self, group, models, reason):
        """回到主线程：填进下拉框，原来选中的还在列表里就留着。"""
        group.fetchButton.setEnabled(True)
        if not models:
            bind(group.status, reason or "获取失败，检查密钥、网络或 Base URL")
            return
        current = group.modelBox.text().strip()
        group.modelBox.clear()
        group.modelBox.addItems(models)
        if current in models:
            group.modelBox.setCurrentIndex(models.index(current))
        else:
            group.modelBox.setText(current)  # 手打的没在列表里也不清掉
        bind(group.status, lambda: T("共 {count} 个").format(count=len(models)))

    def _set_group(self, group, provider, model):
        """把存下来的来源和模型放回一组控件里；填充不算用户操作，别触发换来源的重置。"""
        group.providerBox.blockSignals(True)
        group.providerBox.setCurrentIndex(group.ids.index(provider))
        group.providerBox.blockSignals(False)
        group.keyEdit.clear()
        group.modelBox.clear()
        group.modelBox.setText(model)
        bind(group.status, "", "setText")

    def _load_language(self):
        choice = i18n.selected_language()
        index = next((i for i, (_, code) in enumerate(LANGUAGES) if code == choice), 1)
        self.languageBox.blockSignals(True)
        self.languageBox.setCurrentIndex(index)
        self.languageBox.blockSignals(False)
        bind(self.languageHint, "选择后立即生效，并自动保存。", "setText")
        self.languageOverrideHint.setVisible(bool(os.environ.get("JEVCHAT_LANG", "").strip()))

    def _language_changed(self, index):
        if not 0 <= index < len(LANGUAGES):
            return
        try:
            settings.save(lang_text=LANGUAGES[index][1])
        except Exception:
            self._load_language()
            bind(self.languageHint, "语言保存失败，请检查配置文件是否可写后重试。", "setText")
            return
        i18n.reload(LANGUAGES[index][1])
        self._retranslate()
        bind(self.languageHint, "语言已切换并保存。", "setText")
        if self.on_language_changed:
            self.on_language_changed()

    def _retranslate(self):
        """只重画文字，保留输入、控件状态和进行中的模型请求。"""
        i18n.retranslate(self.win)
        blocked = self.relationshipBox.blockSignals(True)
        for index, (name, _) in enumerate(_RELATIONSHIPS):
            self.relationshipBox.setItemText(index, T(name))
        self.relationshipBox.blockSignals(blocked)
        blocked = self.judgeModeBox.blockSignals(True)
        for index, (name, _) in enumerate(_JUDGE_MODES):
            self.judgeModeBox.setItemText(index, T(name))
        self.judgeModeBox.blockSignals(blocked)
        blocked = self.languageBox.blockSignals(True)
        for index, (name, _) in enumerate(LANGUAGES):
            self.languageBox.setItemText(index, T(name))
        self.languageBox.blockSignals(blocked)
        blocked = self.replyLanguageBox.blockSignals(True)
        for index, (name, _) in enumerate(_REPLY_LANGUAGES):
            self.replyLanguageBox.setItemText(index, T(name))
        self.replyLanguageBox.blockSignals(blocked)
        self._refresh_history_text()

    def _load_settings(self):
        self._load_language()
        relationship = settings.relationship()
        index = next((i for i, (_, value) in enumerate(_RELATIONSHIPS) if value == relationship),
                     len(_RELATIONSHIPS) - 1)
        self.relationshipBox.setCurrentIndex(index)
        self.relEdit.setText(relationship if _RELATIONSHIPS[index][1] is None else "")
        self.relEdit.setVisible(_RELATIONSHIPS[index][1] is None)
        self.styleEdit.setText(settings.style())
        reply_index = next((i for i, (_, value) in enumerate(_REPLY_LANGUAGES)
                            if value == settings.reply_language()), 0)
        self.replyLanguageBox.blockSignals(True)
        self.replyLanguageBox.setCurrentIndex(reply_index)
        self.replyLanguageBox.blockSignals(False)
        self.contextBox.setValue(settings.context())
        self.targetSwitch.setChecked(settings.reply_target())
        if settings.judge_engine() == "jev":
            mode_value = "jev_typesafe" if settings.jev_provider() == "typesafe" else "jev_openrouter"
        else:
            mode_value = "doghead"
        mode_index = next((i for i, (_, value) in enumerate(_JUDGE_MODES)
                           if value == mode_value), 0)
        self.judgeModeBox.blockSignals(True)
        self.judgeModeBox.setCurrentIndex(mode_index)
        self.judgeModeBox.blockSignals(False)
        self.separateJudgeSwitch.blockSignals(True)
        self.separateJudgeSwitch.setChecked(not settings.judge_same_model())
        self.separateJudgeSwitch.blockSignals(False)
        self._set_group(self.jev, settings.jev_provider(), settings.jev_model())
        self._set_group(self.draft, settings.draft_provider(), settings.draft_model())
        self._set_group(self.judge, settings.judge_provider(), settings.judge_model())
        self.draft.baseEdit.setText(settings.draft_base_url())
        self.judge.baseEdit.setText(settings.judge_base_url())
        self.thinkingSwitch.setChecked(settings.thinking())
        self.updateSwitch.setChecked(settings.check_update())
        self.githubRepoEdit.setText(settings.github_repo()
                                    if settings.github_repo() != settings._DEFAULT_GITHUB_REPO else "")
        self.chatlogSwitch.blockSignals(True)
        self.chatlogSwitch.setChecked(settings.chatlog_enabled())
        self.chatlogSwitch.blockSignals(False)
        self.distillBox.setCurrentIndex(["day", "week", "month"].index(settings.distill_period()))
        self._update_distill_visibility()
        self._fill_capture_box()
        self.set_debug_switch(settings.debug_view())  # 屏蔽信号地拨，别在加载时开关一遍窗口
        self._sync_model_fields()  # 上面屏蔽了信号，这里补一次
        self._update_model_visibility()
        self.settingsFeedback.hide()

    def _save(self):
        old_relationship = settings.relationship()
        old_capture = settings.capture_profile()
        relationship = _RELATIONSHIPS[self.relationshipBox.currentIndex()][1]
        relationship = relationship or self.relEdit.text().strip()
        mode_value = self._judge_mode()
        mode = "doghead" if mode_value == "doghead" else "jev"
        separate = self.separateJudgeSwitch.isChecked()
        if mode_value == "jev_typesafe":
            jev_provider = "typesafe"
        elif mode_value == "jev_openrouter":
            jev_provider = "openrouter"
        else:
            jev_provider = self._provider_of(self.jev)
        draft_provider = self._provider_of(self.draft)
        judge_provider = self._provider_of(self.judge)
        base = self.draft.baseEdit.text().strip()
        judge_base = self.judge.baseEdit.text().strip()
        reply_lang = _REPLY_LANGUAGES[max(0, self.replyLanguageBox.currentIndex())][1]
        update_on = self.updateSwitch.isChecked()
        github_repo = self.githubRepoEdit.text().strip()
        from app import update as _update
        if update_on and not _update.api_from_repo(github_repo):
            self._settings_feedback("打开「启动时检查更新」必须先填写有效的 GitHub 地址库"
                                    "（如 https://github.com/owner/repo）。", error=True)
            self.githubRepoEdit.setFocus()
            return
        if not relationship:
            self._settings_feedback("请填写关系背景，或选择一个已有选项。", error=True)
            self.relEdit.setFocus()
            return
        if draft_provider in providers.CUSTOM and not base:
            self._settings_feedback("自定义来源要填 Base URL。", error=True)
            self.draft.baseEdit.setFocus()
            return
        if mode == "doghead" and separate and judge_provider in providers.CUSTOM and not judge_base:
            self._settings_feedback("独立判断的自定义来源要填 Base URL。", error=True)
            self.judge.baseEdit.setFocus()
            return
        required = [self.draft]
        if mode == "jev":
            required.append(self.jev)
        elif separate:  # 狗头军师 + 判断使用独立模型
            required.append(self.judge)
        for group in required:
            provider = self._provider_of(group)
            name = group.table[provider].name
            is_wb = provider == "workbuddy" and group.kind in ("draft", "judge")
            if is_wb:
                try:
                    from core.workbuddy_bridge import available as wb_available
                    bridge_ok = bool(wb_available())
                except Exception:
                    bridge_ok = False
                if not bridge_ok:
                    self._settings_feedback("WorkBuddy 本机桥未运行：请先在终端运行 tools/workbuddy_bridge.mjs。", error=True)
                    return
            elif not group.keyEdit.text().strip() and not group.stored_key():
                self._settings_feedback(lambda group=group:
                                        T("请先填写 {name} 的 API 密钥。").format(name=T(group.keyTitle)), error=True)
                group.keyEdit.setFocus()
                return
            if not group.modelBox.text().strip():
                self._settings_feedback(lambda: T("{name} 请先获取并选择一个模型。").format(name=name), error=True)
                group.modelBox.setFocus()
                return
        try:
            settings.save(relationship, self.contextBox.value(),
                          jev_provider_text=jev_provider,
                          jev_key_text=self.jev.keyEdit.text().strip() or None,
                          jev_model_text=self.jev.modelBox.text().strip(),
                          draft_provider_text=draft_provider,
                          llm_key_text=self.draft.keyEdit.text().strip() or None,
                          draft_model_text=self.draft.modelBox.text().strip(),
                          draft_base_url_text=base,
                          judge_engine_text=mode,
                          judge_same_model_on=not separate,
                          judge_provider_text=judge_provider,
                          judge_key_text=self.judge.keyEdit.text().strip() or None,
                          judge_model_text=self.judge.modelBox.text().strip(),
                          judge_base_url_text=judge_base,
                          reply_target_on=self.targetSwitch.isChecked(),
                          style_text=self.styleEdit.text().strip(),
                          reply_language_text=reply_lang,
                           thinking_on=self.thinkingSwitch.isChecked(),
                           check_update_on=update_on, github_repo_text=github_repo,
                           chatlog_on=self.chatlogSwitch.isChecked(),
                           distill_period_text=["day", "week", "month"][self.distillBox.currentIndex()],
                           capture_profile_text=self._selected_capture_key())
        except Exception:
            self._settings_feedback("保存失败，请检查配置文件是否可写后重试。", error=True)
            return
        self._load_settings()
        self._render_targets()  # 开关刚改过，回到首页时这一行该显该藏得重算一次
        self._settings_feedback("设置已保存，将用于下一次回复。")
        self.setupButton.hide()
        if not self.cands and not self._busy:
            self._empty_text()
            self.set_status("设置已就绪，等待新消息", "idle")
        if relationship != old_relationship and self.on_relationship_change:
            self.on_relationship_change(old_relationship, relationship)
        new_capture = settings.capture_profile()
        if new_capture != old_capture and self.on_capture_target:
            self.on_capture_target(new_capture)  # 切换采集对象：重开子进程 / 清空会话

    def _debug_toggled(self, on):
        """调试视图独立于「保存设置」：拨一下就开窗/收窗，顺手落盘，重启还在。"""
        settings.save(debug_view_on=on)
        if self.on_toggle_debug:
            self.on_toggle_debug(on)

    def set_debug_switch(self, on):
        """调试窗被用户直接关掉时把开关拨回去；屏蔽信号，免得又回调一圈。"""
        self.debugSwitch.blockSignals(True)
        self.debugSwitch.setChecked(on)
        self.debugSwitch.blockSignals(False)

    def _settings_feedback(self, text, error=False):
        color = "#b44832" if error else _GREEN
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(self.settingsFeedback, qss, qss)
        bind(self.settingsFeedback, text)
        self.settingsFeedback.show()

    def open_settings(self):
        if self.pages.currentWidget() != self.settingsPage:
            self._load_settings()
        self.pages.setCurrentWidget(self.settingsPage)
        self.settingsButton.setEnabled(False)
        self.languageBox.setFocus()
        self.settingsPage.verticalScrollBar().setValue(0)

    def _back_home(self):
        self.jev.keyEdit.clear()
        self.judge.keyEdit.clear()
        self.draft.keyEdit.clear()
        self.pages.setCurrentWidget(self.home)
        self.settingsButton.setEnabled(True)

    def _fill(self, index):
        if self._busy or not self._current or index >= len(self.cands):
            return
        try:
            self.on_fill(self.cands[index])
        except Exception as e:
            # 状态栏保持友好文案；真实原因和压缩堆栈进聊天记录，认得出是哪一步炸的
            import traceback
            self.set_status("未能填入，请确认聊天窗口可用后重试，或复制回复。", "error")
            self.log(f"[填入失败] {type(e).__name__}: {e}")
            self.log(f"[填入失败堆栈] {' '.join(traceback.format_exc().split())[:300]}")
            return
        self.set_status("已尝试填入，请确认内容后发送。", "success")

    def _copy(self, index):
        if self._busy or not self._current or index >= len(self.cands):
            return
        self.app.clipboard().setText(self.cands[index])
        self.set_status("回复已复制，可粘贴并修改。", "success")

    def _capture_toggled(self, on):
        """用户自己拨的开关：界面先改，再通知父进程去开/停采集。"""
        self._capture_text(on)
        if self.on_toggle_capture:
            self.on_toggle_capture(on)

    def set_update(self, latest, url):
        """main.py 后台线程查到比当前新的版本才会调这个。只显示版本号和 Release 链接，别的什么都没有。"""
        bind(self.updateLabel, lambda: T("有新版本 v{version}").format(version=latest))
        self.updateLink.setUrl(url)
        self.updateBar.show()

    def set_capture(self, on, reason=""):
        """父进程回报的状态：只改界面，不回调（不然和父进程来回打架）。reason 为空用默认说明。"""
        self.captureSwitch.blockSignals(True)
        self.captureSwitch.setChecked(on)
        self.captureSwitch.blockSignals(False)
        self._capture_text(on, reason)

    def _capture_text(self, on, reason=""):
        """开关状态对应的状态行和空态文案。已有的候选不受影响，暂停了照样能填入/复制。"""
        configured = settings.has_key()
        if not on:
            self.set_status(reason or "采集已暂停，聊天内容不再读取", "warning")
        elif configured:
            self.set_status("等待新消息", "idle")
        else:
            self.set_status("请先在设置中配置模型", "warning")
        if self._busy or self.cands:  # 正在生成或已有候选时，空态卡片本来就看不见
            return
        if not on:
            bind(self.emptyTitle, "采集已暂停", "setText")
            bind(self.emptyHint, "聊天内容暂时不再读取。\n打开标题栏的开关，继续接收新消息。", "setText")
            self.setupButton.setVisible(not configured)
        else:
            self._empty_text()

    def set_busy(self, busy):
        self._busy = busy
        self.progress.setVisible(busy)
        if busy:
            self.invalidate_replies()
            self.progress.start()
            self.set_status("正在根据新消息整理回复…", "busy")
            if not self.cands:
                bind(self.emptyTitle, "正在想一句合适的回复", "setText")
                bind(self.emptyHint, "正在结合上下文生成建议，稍等一下。", "setText")
                self.setupButton.hide()
        else:
            self.progress.stop()
            if not self.cands:
                self._empty_text()
        for card in self.cards:
            card.set_available(self._current and not busy)

    def _empty_text(self):
        """空态卡片的默认文案，配好没配好两套说法。"""
        configured = settings.has_key()
        bind(self.emptyTitle, "等待对方的新消息" if configured else "先设置，再开始")
        bind(self.emptyHint, "保持聊天窗口打开。\n收到新消息后，回复建议会出现在这里。"
                            if configured else "配置模型和关系背景，\n让建议更贴近你们的对话。")
        self.setupButton.setVisible(not configured)

    def invalidate_replies(self):
        self._current = False
        if self.cands:
            bind(self.updated, "上次建议", "setText")
        for card in self.cards:
            card.set_available(False)

    def set_status(self, text, kind="idle"):
        colors = {"idle": _MUTED, "busy": _GREEN, "success": _GREEN,
                  "warning": "#93611d", "error": "#b44832"}
        markers = {"idle": "●", "busy": "●", "success": "✓", "warning": "!", "error": "!"}
        qss = f"BodyLabel {{ color: {colors.get(kind, _MUTED)}; background: transparent; }}"
        setCustomStyleSheet(self.status, qss, qss)
        bind(self.status, lambda: f"{markers.get(kind, '●')}  {text() if callable(text) else T(text)}")
        if kind == "error" and self._busy:
            self.set_busy(False)
        if kind == "error" and not self.cands:
            bind(self.emptyTitle, "暂时没有可用的回复", "setText")
            bind(self.emptyHint, "请按上方提示处理。收到新的对方消息后会再次尝试。", "setText")
            self.setupButton.setVisible(not settings.has_key())

    def _toggle_history(self):
        self.feed.setVisible(self.feed.isHidden())
        self._history_title()

    def _history_title(self):
        action = "展开聊天记录" if self.feed.isHidden() else "收起聊天记录"
        count = self.counts.get(self._shown, 0)
        bind(self.historyButton, lambda: T(action) + (f" · {count}" if count else ""))

    @staticmethod
    def _log_text(entry):
        if isinstance(entry, str):  # 诊断信息保持原文
            return entry
        who, name, text, timestamp = entry
        speaker = (name or T("对方")) if who == "her" else T("我")
        return f"{timestamp}  {speaker}\n{text}\n"

    def _refresh_history_text(self):
        bar = self.feed.verticalScrollBar()
        position = bar.value()
        follow = position >= bar.maximum() - 4
        self.feed.setPlainText("\n".join(self._log_text(entry) for entry in self._feed_entries))
        bar.setValue(bar.maximum() if follow else position)

    def log(self, line):
        """采集状态行：只进正在看的那个会话，不按会话存。"""
        bar = self.feed.verticalScrollBar()
        follow = self.feed.isHidden() or bar.value() >= bar.maximum() - 4
        self._feed_entries.append(line)
        del self._feed_entries[:-_LOG_LINES]
        self.feed.appendPlainText(self._log_text(line))
        if follow:
            bar.setValue(bar.maximum())

    def log_message(self, who, text, name="", timestamp=None, chat=None):
        """按会话存一份；只有正在看的那个会往显示区里写。"""
        chat = chat or self._shown
        timestamp = timestamp or datetime.now().strftime("%H:%M")
        self.counts[chat] = self.counts.get(chat, 0) + 1
        lines = self.feeds.setdefault(chat, [])
        lines.append((who, name, text, timestamp))
        del lines[:-_LOG_LINES]
        if who == "her":
            self.hers[chat] = text
        self._add_chat(chat)
        if chat != self._shown:
            return
        self.log(lines[-1])
        self._show_recent(chat)
        self._history_title()

    def _show_recent(self, chat):
        """面板显示该会话最近五轮（最多 10 条，含我和对方）；判断/起草也使用同一窗口。"""
        entries = self.feeds.get(chat, [])[-RECENT_MESSAGE_LIMIT:]
        if not entries:
            self.context.hide()
            return
        lines = []
        for who, name, text, _timestamp in entries:
            speaker = T("我") if who == "me" else (name or T("对方"))
            clean = str(text).replace("\r", " ").replace("\n", " / ")
            if len(clean) > 120:
                clean = clean[:120] + "…"
            lines.append(f"{speaker}：{clean}")
        self.recentDialogue.setPlainText("\n".join(lines))
        bar = self.recentDialogue.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.context.show()

    def current_chat(self):
        """界面上正在看的会话（不一定是微信当前开着的那个）。"""
        return self._shown

    def set_chat(self, title):
        """微信切到了哪个会话：登记进下拉框并自动跟过去，不触发用户选择的回调。"""
        if not title:
            return
        browsing = self._shown != self._chat  # 正看着的就是它、但之前是「浏览中」：也得重画，把填入放开
        self._chat = title
        self._add_chat(title)
        if title != self._shown or browsing:
            self.chatBox.blockSignals(True)
            self.chatBox.setCurrentIndex(self.chatBox.findText(title))
            self.chatBox.blockSignals(False)
            self._switch_to(title)
        self._follow_text()

    def _add_chat(self, title):
        """新会话自动进下拉框；addItem 添第一条时会自己选中，别让它触发切换。"""
        if not title or self.chatBox.findText(title) >= 0:
            return
        self.chatBox.blockSignals(True)
        self.chatBox.addItem(title)
        self.chatBox.blockSignals(False)

    def _on_chat_selected(self, index):
        """用户自己挑了一个会话：只换看的内容，微信那边不动。"""
        title = self.chatBox.itemText(index)
        if title and title != self._shown:
            self._switch_to(title)

    def _switch_to(self, title):
        """换正在看的会话：记录、对方最近说、条数、上次的建议一起换过去。"""
        self._shown = title
        self._feed_entries = list(self.feeds.get(title, []))
        self._refresh_history_text()
        self.feed.verticalScrollBar().setValue(self.feed.verticalScrollBar().maximum())
        self._show_recent(title)
        self._history_title()
        self._follow_text()
        self._render_targets()
        self.show_cached(self.result_of(title) if self.result_of else None)

    def set_targets(self, chat, senders, current):
        """某个会话的发言人名单（最近的在前）和当前回复对象；正看着它才重画。"""
        self.targets[chat] = (list(senders), current)
        if chat == self._shown:
            self._render_targets()

    def _render_targets(self):
        """开关关着、或这个会话没有发言人（单聊），这一行就不出现。
        重填下拉框时屏蔽信号，别把自己的填充当成用户挑的。"""
        senders, current = self.targets.get(self._shown, ([], None))
        visible = bool(senders) and settings.reply_target()
        self.targetRow.setVisible(visible)
        if not visible:
            return
        self.targetBox.blockSignals(True)
        self.targetBox.clear()
        self.targetBox.addItems(senders)
        self.targetBox.setCurrentIndex(senders.index(current) if current in senders else 0)
        self.targetBox.blockSignals(False)

    def _on_target_selected(self, index):
        """用户挑了回复对象。浏览别的会话时改的就是那个会话的对象——记录、候选也都按会话走，口径一致。"""
        name = self.targetBox.itemText(index)
        if not name:
            return
        senders, _ = self.targets.get(self._shown, ([], None))
        self.targets[self._shown] = (senders, name)
        self.set_status(lambda: T("按「{name}」重新生成…").format(name=name), "busy")
        if self.on_target_change:
            self.on_target_change(self._shown, name)

    def at_prefix_enabled(self):
        """填入时要不要带「@名字 」前缀（只记在界面上，不落盘）。"""
        return self.atCheck.isChecked()

    def _follow_text(self):
        bind(self.chatFollow, ("跟随" if self._shown == self._chat else "浏览中") if self._chat else "")

    def show_cached(self, result):
        """把某个会话上次的结果放回界面；没有就回到空态。浏览别的会话时只给看不给填——
        微信当前开着的不是它，填进去就串会话了。"""
        if result:
            self.show(result)
        else:
            self.cands = []
            self._clear_cards()
            self.insight.hide()
            self.referenceNote.hide()
            self.empty.show()
            bind(self.updated, "", "setText")
            self._empty_text()
        if self._shown != self._chat:
            self.invalidate_replies()
            self.set_status(lambda: T("正在浏览「{name}」，只看不填；切回这个会话才能用。").format(name=self._shown))

    def show(self, result):
        """按推荐顺序展示，按钮始终绑定 candidates 的原始索引。"""
        self.cands = result["candidates"]
        self.set_busy(False)
        self._current = bool(self.cands)
        self._clear_cards()
        best = result.get("best_index", 0)
        if best not in range(len(self.cands)):
            best = 0
        raw_scores = result.get("scores") or []
        scores = [raw_scores[i] if i < len(raw_scores) else None for i in range(len(self.cands))]
        if not any(scores):  # 全 0/None（旧结果或接口未返回）就不展示百分比
            scores = [None] * len(self.cands)
        source_label = str(result.get("reply_source") or result.get("reply_pack") or "通用")
        loaded_modules = result.get("loaded_modules") or []
        # 按概率降序排，推荐位（API 给的 choice）强制第一，同分按原索引
        order = sorted(range(len(self.cands)), key=lambda i: (i != best, -(scores[i] or 0), i))
        for position, index in enumerate(order):
            card = _ReplyCard(self, index, recommended=index == best, number=position,
                              score=scores[index], source=source_label)
            self.replyBox.addWidget(card)
            self.cards.append(card)
        reply_to = result.get("reply_to")
        bind(self.insightTitle, lambda: T("对话参考 · 回复给 {name}").format(name=reply_to)
             if reply_to else T("对话参考"))
        answers = result.get("answers") or {}
        is_followup = result.get("mode") == "followup"
        if is_followup:
            bind(self.summary, lambda: T("续聊备选 · 挑一条自然接下去"))
            bind(self.intent, lambda: T("对方还没回复；不催促，顺着刚才的话题或相关近况轻松续聊。"))
        else:
            bind(self.summary, lambda: T("建议：") + _choice(answers, "best_action"))
            bind(self.intent, lambda: T("可能意图 · ") + _choice(answers, "true_intent") +
                                     "\n" + T("可能需要 · ") + _choice(answers, "she_needs"))
        bind(self.replySource, lambda: T("回复来源：") + T(source_label))
        self.replySource.setToolTip(("按需加载：" + " + ".join(loaded_modules)) if loaded_modules else "")
        summary = str(result.get("judgment_summary") or "")
        bind(self.strategy, lambda: (T("思路 · ") + summary) if summary else "")
        self.strategy.setVisible(bool(summary))
        topic_text = str(result.get("topic") or "").strip()
        domain_text = str(result.get("domain") or "").strip()
        topic_display = topic_text + (f"（{domain_text}）" if domain_text and domain_text not in topic_text else "")
        bind(self.topic, lambda: (T("话题 · ") + topic_display) if (topic_text or domain_text) else "")
        self.topic.setVisible(bool(topic_text or domain_text))
        score = (answers.get("danger_level") or {}).get("score")
        valid_score = isinstance(score, (int, float)) and isfinite(score) and 0 <= score <= 9
        bind(self.tension, lambda: f"{T('紧张度')} {score:.0f}/9" if valid_score else T("紧张度待判断"))
        self.tension.setVisible(not is_followup)
        color = "#996819" if valid_score and score >= 3 else _MUTED
        if valid_score and score >= 6:
            color = "#b44832"
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(self.tension, qss, qss)
        self.empty.setVisible(not self.cands)
        self.insight.setVisible(bool(self.cands))
        self.referenceNote.setVisible(bool(self.cands) and not self._compact)
        updated_at = datetime.now().strftime("%H:%M")
        bind(self.updated, lambda: updated_at + " " + T("更新"))
        if self.cands:
            self.set_status("续聊备选已更新，挑一句自然接下去" if is_followup else "建议已更新，选一句适合你的回复", "success")
        else:
            self.set_status("未生成可用回复，请等待下一条新消息。", "error")

    def _clear_cards(self):
        for card in self.cards:
            self.replyBox.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []

    def after(self, ms, fn):
        QTimer.singleShot(ms, fn)

    def run(self):
        self.app.exec()
