"""侧栏、标题栏、消息与任务悬浮条。"""

import time

from PyQt5.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QApplication, QFrame, QGraphicsDropShadowEffect, QWidget

from .. import VERSION
from .widgets import Elided, button, clear, column, decorate, frame, glyph, label, row

PAGES = (
    ("工作台", "grid"),
    ("脚本库", "library"),
    ("设备管理", "device"),
    ("同步器", "sync"),
    ("实用工具", "tools"),
    ("系统设置", "settings"),
)


class Sidebar(QFrame):
    def __init__(self, window):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(198)
        box = column(self, (9, 38, 9, 22), 8)
        brand = row(margin=(12, 0, 4, 0), gap=10)
        brand.addWidget(glyph("logo", 40))
        name = column(gap=0)
        name.addWidget(label("Fuchen", "brand"))
        name.addWidget(label(VERSION, "buildVersion"))
        brand.addLayout(name)
        brand.addStretch()
        box.addLayout(brand)
        box.addSpacing(18)
        self.nav = []
        for i, (name, symbol) in enumerate(PAGES):
            if symbol == "settings":
                box.addStretch()
                folder = button("   本地文件夹", "folder", "nav", 43, window.open_folder, 24)
                folder.setProperty("small", True)
                box.addWidget(folder)
            b = button("   " + name, symbol, "nav", 46, lambda _, n=i: window.show_page(n), 25)
            b.setCheckable(True)
            if symbol == "settings":
                b.setProperty("small", True)
            self.nav.append(b)
            box.addWidget(b)

    def select(self, index):
        for i, b in enumerate(self.nav):
            b.setChecked(index == i)
            decorate(b)


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__()
        self.host = window
        box = row(self)
        box.addStretch()
        self.pin_button = button("", "pin", "caption", 35, self.pin, 18, "窗口置顶")
        self.pin_button.setCheckable(True)
        minimize = button("", "min", "caption", 35, window.showMinimized, 17, "最小化")
        self.maximum = button("", "max", "caption", 35, self.toggle, 15, "最大化")
        close = button("", "close", "close", 35, window.close, 18, "关闭")
        for b in (self.pin_button, minimize, self.maximum, close):
            b.setFixedWidth(42)
            box.addWidget(b)

    def pin(self, checked):
        # 直接更新已有 QWindow，保持窗口句柄、位置及可见状态。
        handle = self.host.windowHandle()
        flags = handle.flags()
        if checked:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        handle.setFlags(flags)
        tip = "取消置顶" if checked else "窗口置顶"
        self.pin_button.setToolTip(tip)
        self.pin_button.setAccessibleName(tip)
        self.pin_button.setProperty("symbol", ("pinned" if checked else "pin", "", 18))
        decorate(self.pin_button)

    def toggle(self):
        if self.host.isMaximized():
            self.host.showNormal()
        else:
            self.host.showMaximized()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggle()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.host.windowHandle().startSystemMove()


class Notice(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("notice")
        self.box = row(self, (16, 8, 11, 8), 10)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setColor(QColor(10, 25, 54, 60))
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        self.setGraphicsEffect(shadow)
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.setDuration(200)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def display(self, text, actions=(), sticky=False):
        # 先隐藏再替换内容，让新按钮在首次计算宽度时就参与布局。
        self.hide()
        self.timer.stop()
        clear(self.box)
        self.box.addWidget(glyph("info", 22, "notice_accent"))
        self.text = Elided(text.replace("\n", " "), "bold")
        self.box.addWidget(self.text, 1)
        for name, callback in actions:
            self.box.addWidget(
                button(name, role="link", height=36, handler=lambda _, func=callback: self._call(func))
            )
        if not sticky:
            self.box.addWidget(
                button("", "close", "plain", 32, self.hide, 16, "关闭提示", tint="notice_ink")
            )
            self.timer.start(8500 if actions else 5200)
        self.reposition()
        self.show()
        self.raise_()
        if QApplication.isEffectEnabled(Qt.UI_General):
            self.slide.setStartValue(self.pos() + QPoint(0, 18))
            self.slide.setEndValue(self.pos())
            self.slide.start()

    def _call(self, func):
        self.hide()
        func()

    def hideEvent(self, event):
        if self.isHidden():  # 主窗口临时隐藏时仍保留提示的超时计时。
            self.slide.stop()
            self.timer.stop()
        super().hideEvent(event)

    def reposition(self):
        if not self.box.count():
            return
        self.slide.stop()
        host = self.parentWidget()
        # Elided 的宽度策略为 Ignored，布局只为它预留了最小宽度。
        content = self.sizeHint().width() + self.text.fontMetrics().horizontalAdvance(self.text.full)
        w = min(760, host.width() - 265, max(250, content))
        self.setGeometry((host.width() + 198 - w) // 2, host.height() - 92, w, 55)


class TaskBar(QWidget):
    """穿透鼠标事件，确保悬浮条不会遮挡回放的点击目标。"""

    def __init__(self):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput,
        )
        # 外窗只提供透明画布，圆角和底色交给内层面板，避免四角露出系统底色。
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        panel = frame("taskBar")
        row(self).addWidget(panel)
        box = row(panel, (15, 8, 17, 8), 10)
        box.addWidget(glyph("logo", 27))
        self.status, self.elapsed, self.hint = label("", "bold"), label("", "blue"), label("", "muted")
        for w in (self.status, self.elapsed, self.hint):
            box.addWidget(w)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.start_at = 0

    def begin(self, mode, stop):
        self.mode, self.stop = mode, stop
        self.timer.stop()
        self.elapsed.clear()
        self.status.setText("准备" + mode)
        self.hint.setText("Esc 取消")
        self.setFixedSize(380, 51)
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - 190, area.y() + 18)
        self.show()

    def phase(self, kind, index):
        if kind == "倒计时":
            self.status.setText("即将" + self.mode)
            self.elapsed.setText(f"{index} 秒")
            return
        if not self.timer.isActive():
            self.start_at = time.monotonic()
            self.timer.start(250)
            self.tick()
        self.status.setText("录制中" if kind == "录制" else f"{kind}中  ·  第 {index} 次")
        self.hint.setText(self.stop + (" 停止并保存" if kind == "录制" else " 停止"))

    def tick(self):
        secs = int(time.monotonic() - self.start_at)
        self.elapsed.setText(f"{secs // 60:02}:{secs % 60:02}")

    def finish(self):
        self.timer.stop()
        self.hide()
