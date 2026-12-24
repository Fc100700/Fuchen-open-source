"""实时窗口拾取。用 Win32 像素检测窗口，用 Qt 逻辑坐标绘制遮罩。"""

from dataclasses import dataclass

import win32api
import win32con
import win32gui
from pynput import mouse
from PyQt5.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget
from pywintypes import error as Win32Error


@dataclass(frozen=True)
class WindowInfo:
    screen: tuple
    client: tuple
    handle: int
    title: str
    rect: tuple


def window_at_cursor():
    pos = win32api.GetCursorPos()
    handle = win32gui.WindowFromPoint(pos)
    if not handle:
        return None
    rect = win32gui.GetWindowRect(handle)
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        return None
    try:
        title = win32gui.GetWindowText(handle)
    except Win32Error:
        title = ""
    return WindowInfo(pos, win32gui.ScreenToClient(handle, pos), handle, title, rect)


def target_rect(info, cursor, ratio):
    """以光标为两套坐标系的共同锚点，兼顾负坐标和跨屏缩放。"""
    x, y = info.screen
    left, top, right, bottom = info.rect
    return QRect(
        cursor.x() + round((left - x) / ratio),
        cursor.y() + round((top - y) / ratio),
        round((right - left) / ratio),
        round((bottom - top) / ratio),
    )


class ScreenMask(QWidget):
    changed = pyqtSignal(object)
    finished = pyqtSignal()
    right_click = pyqtSignal()

    def __init__(self, parent):
        super().__init__(
            parent,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.timer = QTimer(self, interval=35)
        self.timer.timeout.connect(self.update_coordinates)
        self.right_click.connect(self.close, Qt.QueuedConnection)
        self.listener = None
        self.info = None
        self.target = QRect()
        self.cursor = QPoint()

    def start(self):
        if self.timer.isActive():
            return
        self.info = None
        self.listener = mouse.Listener(win32_event_filter=self._mouse_event)
        self.listener.start()
        self.timer.start()
        self.update_coordinates()
        if self.timer.isActive():
            self.show()

    def _mouse_event(self, message, data):
        # 仅在查看期间消费用于退出的右键，避免弹出目标程序的菜单。
        listener = self.listener
        if listener and message in (win32con.WM_RBUTTONDOWN, win32con.WM_RBUTTONUP):
            if message == win32con.WM_RBUTTONUP:
                self.right_click.emit()
            listener.suppress_event()
        return False

    def update_coordinates(self):
        if win32api.GetAsyncKeyState(win32con.VK_ESCAPE) & 0x8000:
            self.close()
            return
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        geometry = screen.geometry()
        if self.geometry() != geometry:
            self.setGeometry(geometry)
        cursor = pos - geometry.topLeft()
        try:
            info = window_at_cursor()
        except (Win32Error, OSError):
            # 鼠标经过正在关闭的窗口时，下一帧重新检测。
            info = None
        if info == self.info and cursor == self.cursor:
            return
        self.info, self.cursor = info, cursor
        self.target = target_rect(info, cursor, screen.devicePixelRatio()) if info else QRect()
        self.changed.emit(info)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(12, 24, 49, 82))
        if self.target.isValid():
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.fillRect(self.target, Qt.transparent)
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor("#3370FF"), 2))
            painter.drawRect(self.target.adjusted(1, 1, -1, -1))

        width, height = 316, 155
        x, y = self.cursor.x() + 18, self.cursor.y() + 18
        if x + width > self.width():
            x = self.cursor.x() - width - 18
        if y + height > self.height():
            y = self.cursor.y() - height - 18
        x, y = max(0, x), max(0, y)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#536482"))
        painter.setBrush(QColor(16, 27, 51, 244))
        painter.drawRoundedRect(QRect(x, y, width, height), 12, 12)
        painter.setPen(QColor("#ffffff"))
        info = self.info
        if info:
            title = painter.fontMetrics().elidedText(info.title or "无标题", Qt.ElideRight, width - 32)
            painter.drawText(x + 16, y + 26, title)
            for i, (name, value) in enumerate(
                (("句柄", info.handle), ("屏幕坐标", info.screen), ("客户区坐标", info.client))
            ):
                painter.setPen(QColor("#adbee0"))
                painter.drawText(x + 16, y + 54 + 25 * i, name)
                painter.setPen(QColor("#ffffff"))
                painter.drawText(x + 122, y + 54 + 25 * i, str(value))
        else:
            painter.drawText(x + 16, y + 26, "当前位置没有可用窗口")
        painter.setPen(QColor("#394b6b"))
        painter.drawLine(x + 16, y + 116, x + width - 16, y + 116)
        painter.setPen(QColor("#99c0ff"))
        painter.drawText(x + 16, y + 140, "移动鼠标查看   ·   右键或 Esc 退出")

    def closeEvent(self, event):
        if self.timer.isActive():
            self.timer.stop()
            listener, self.listener = self.listener, None
            if listener:
                listener.stop()
            self.finished.emit()
        event.accept()
