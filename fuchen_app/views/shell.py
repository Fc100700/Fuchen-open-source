"""侧栏、标题栏、消息与任务悬浮条。"""

import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QApplication, QFrame, QWidget

from .. import VERSION
from .widgets import Elided, button, clear, column, decorate, glyph, label, row

PAGES = (
    ("工作台", "grid"),
    ("脚本库", "library"),
    ("设备管理", "device"),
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
            if symbol == "tools":
                self.qq_send = button(
                    "   QQ Send", "send", "nav", 46, lambda: window.notice("功能正在开发"), 25
                )
                box.addWidget(self.qq_send)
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
        self.box = row(self, (16, 8, 11, 8), 13)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def display(self, text, actions=(), sticky=False):
        clear(self.box)
        self.box.addWidget(glyph("info", 22))
        self.text = Elided(text.replace("\n", " "), "bold")
        self.box.addWidget(self.text, 1)
        for name, callback in actions:
            self.box.addWidget(
                button(name, role="link", height=36, handler=lambda _, func=callback: self._call(func))
            )
        if not sticky:
            self.box.addWidget(button("", "close", "plain", 31, self.hide, 16, "关闭提示"))
        self.timer.stop()
        if not sticky:
            self.timer.start(8500 if actions else 5200)
        self.reposition()
        self.show()
        self.raise_()

    def _call(self, func):
        self.hide()
        func()

    def reposition(self):
        host = self.parentWidget()
        w = min(760, host.width() - 265)
        self.setGeometry((host.width() + 198 - w) // 2, host.height() - 92, w, 55)


class TaskBar(QFrame):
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
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("notice")
        box = row(self, (15, 8, 17, 8), 10)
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
