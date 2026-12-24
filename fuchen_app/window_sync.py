"""将前台主窗口的真实点击异步投递到用户选定的客户区，不控制系统指针。"""

import ctypes
import os
import threading
import time
from dataclasses import dataclass
from queue import Empty, Full, Queue

import win32api
import win32con as wc
import win32gui as gui
import win32process
from pynput import mouse
from PyQt5.QtCore import QThread, pyqtSignal
from pywintypes import error as WinError

WINDOW_ERRORS = (WinError, OSError)
MESSAGE_ERRORS = (*WINDOW_ERRORS, ValueError)
BUTTONS = {
    "left": (wc.WM_LBUTTONDOWN, wc.WM_LBUTTONUP, wc.MK_LBUTTON),
    "right": (wc.WM_RBUTTONDOWN, wc.WM_RBUTTONUP, wc.MK_RBUTTON),
    "middle": (wc.WM_MBUTTONDOWN, wc.WM_MBUTTONUP, wc.MK_MBUTTON),
}
CHILD_FLAGS = wc.CWP_SKIPINVISIBLE | wc.CWP_SKIPDISABLED | wc.CWP_SKIPTRANSPARENT


def program_path(pid):
    try:
        process = win32api.OpenProcess(wc.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        try:
            buf = ctypes.create_unicode_buffer(32768)
            length = ctypes.c_ulong(len(buf))
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(
                ctypes.c_void_p(int(process)), 0, buf, ctypes.byref(length)
            ):
                return buf.value
        finally:
            process.Close()
    except WINDOW_ERRORS:
        pass
    return ""


def client_size(hwnd):
    return gui.GetClientRect(hwnd)[2:]


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    tid: int
    kind: str
    title: str
    program: str
    size: tuple

    @property
    def description(self):
        name = os.path.basename(self.program) or f"PID {self.pid}"
        return f"{name}   ·   {self.size[0]} × {self.size[1]}   ·   HWND {self.hwnd}"

    def valid(self):
        # 关闭窗口后句柄可能复用，重新核对线程、进程和窗口类。
        try:
            return (
                gui.IsWindow(self.hwnd)
                and tuple(win32process.GetWindowThreadProcessId(self.hwnd)) == (self.tid, self.pid)
                and gui.GetClassName(self.hwnd) == self.kind
            )
        except WINDOW_ERRORS:
            return False


def describe_window(hwnd, *, listing=False):
    try:
        if not hwnd:
            return None
        hwnd = gui.GetAncestor(hwnd, wc.GA_ROOT)
        if not hwnd or not gui.IsWindowVisible(hwnd) or hwnd == gui.GetDesktopWindow():
            return None
        tid, pid = win32process.GetWindowThreadProcessId(hwnd)
        kind = gui.GetClassName(hwnd)
        if pid == os.getpid() or kind in (
            "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"
        ):
            return None
        size = client_size(hwnd)
        if min(size) <= 0:
            return None
        title = gui.GetWindowText(hwnd)
        if listing and not title and gui.GetWindowLong(hwnd, wc.GWL_EXSTYLE) & wc.WS_EX_TOOLWINDOW:
            return None
        return Window(hwnd, pid, tid, kind, title or "无标题", program_path(pid), size)
    except WINDOW_ERRORS:
        return None


def window_list():
    windows = []

    def collect(hwnd, _):
        item = describe_window(hwnd, listing=True)
        if item:
            windows.append(item)
        return True

    gui.EnumWindows(collect, None)
    return windows


def window_under_cursor():
    try:
        return describe_window(gui.WindowFromPoint(win32api.GetCursorPos()))
    except WINDOW_ERRORS:
        return None


def map_point(point, source, target, scaled):
    """坐标均为客户区像素，原像素模式下越界时跳过，避免误点边缘。"""
    if min(*source, *target) <= 0 or any(x < 0 or x >= n for x, n in zip(point, source)):
        return None
    if scaled:
        return tuple(min(m - 1, round(x * m / n)) for x, n, m in zip(point, source, target))
    return point if all(x < n for x, n in zip(point, target)) else None


def recipient(window, point, children):
    hwnd = window.hwnd
    if children:
        screen = gui.ClientToScreen(hwnd, point)
        while True:
            child = gui.ChildWindowFromPointEx(hwnd, point, CHILD_FLAGS)
            if not child or child == hwnd:
                break
            if win32process.GetWindowThreadProcessId(child)[1] != window.pid:
                break
            hwnd = child
            point = gui.ScreenToClient(hwnd, screen)
    return hwnd, point


def pack_point(point):
    x, y = point
    if not (-32768 <= x <= 32767 and -32768 <= y <= 32767):
        raise ValueError("点击坐标超出窗口消息范围。")
    return (x & 0xFFFF) | ((y & 0xFFFF) << 16)


class Receiver:
    """每个跟随窗口单独保存已投递的按下事件，松开必须回到原控件。"""

    def __init__(self, window, scaled, children):
        self.window = window
        self.scaled, self.children = scaled, children
        self.held = {}
        self.sent = self.errors = 0
        self.status = "就绪"
        self.closed = False

    def check(self):
        if self.closed or not self.window.valid():
            self.closed = True
            self.held.clear()
            self.status = "已失效"
            return False
        return True

    def _mask(self):
        return sum(BUTTONS[key][2] for key in self.held)

    def release(self, key):
        if key not in self.held or not self.check():
            return
        hwnd, position = self.held.pop(key)
        try:
            if hwnd != self.window.hwnd and (
                not gui.IsChild(self.window.hwnd, hwnd)
                or win32process.GetWindowThreadProcessId(hwnd)[1] != self.window.pid
            ):
                raise ValueError("原控件已失效")
            gui.PostMessage(hwnd, BUTTONS[key][1], self._mask(), position)
            self.sent += 1
        except MESSAGE_ERRORS:
            self.errors += 1
            self.status = "松开失败"

    def release_all(self):
        for key in tuple(self.held):
            self.release(key)

    def send(self, key, value, point, size):
        if key in BUTTONS and not value:
            self.release(key)
            return
        if not self.check():
            return
        root = self.window.hwnd
        try:
            if gui.IsIconic(root) or not gui.IsWindowVisible(root) or not gui.IsWindowEnabled(root):
                self.status = "窗口不可用"
                self.errors += 1
                return
            pos = map_point(point, size, client_size(root), self.scaled)
            if pos is None:
                self.status = "坐标越界"
                self.errors += 1
                return
            hwnd, pos = recipient(self.window, pos, self.children)
            if key in BUTTONS:
                self.release(key)
                down, _, flag = BUTTONS[key]
                packed = pack_point(pos)
                gui.PostMessage(hwnd, down, self._mask() | flag, packed)
                self.held[key] = hwnd, packed
            else:
                # 滚轮消息使用屏幕坐标。pywin32 未定义 WM_MOUSEHWHEEL。
                msg = wc.WM_MOUSEWHEEL if key == "vertical" else 0x020E
                delta = (value * wc.WHEEL_DELTA & 0xFFFF) << 16
                position = pack_point(gui.ClientToScreen(hwnd, pos))
                gui.PostMessage(hwnd, msg, self._mask() | delta, position)
            self.sent += 1
            self.status = "已投递"
        except MESSAGE_ERRORS:
            self.errors += 1
            self.status = "投递失败"


class SyncWorker(QThread):
    progress = pyqtSignal(str, object, float)

    def __init__(self, source, targets, buttons, scaled=True, children=True):
        super().__init__()
        self.source = source
        self.targets = [Receiver(w, scaled, children) for w in targets]
        self.buttons = frozenset(buttons)
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.events = Queue(maxsize=512)
        self.captured = set()
        self.dispatch_ms = -1.0
        self.error = ""

    def foreground(self):
        try:
            return gui.GetForegroundWindow() == self.source.hwnd
        except WINDOW_ERRORS:
            return False

    def capture(self, key, value, x, y):
        # 钩子里不遍历跟随窗口。按下必须来自主窗口，移出窗口也要处理配对的松开。
        if self.stop.is_set() or self.paused.is_set():
            return
        try:
            if key in BUTTONS and not value:
                if key not in self.captured:
                    return
                self.captured.remove(key)
                point = size = None
            else:
                if not self.foreground():
                    return
                hit = gui.WindowFromPoint((x, y))
                if not hit or gui.GetAncestor(hit, wc.GA_ROOT) != self.source.hwnd:
                    return
                point = gui.ScreenToClient(self.source.hwnd, (x, y))
                size = client_size(self.source.hwnd)
                if map_point(point, size, size, False) is None:
                    return
                if key in BUTTONS:
                    self.captured.add(key)
            self.events.put_nowait((time.monotonic(), key, value, point, size))
        except Full:
            self.error = "点击队列已满，已停止同步。"
            self.stop.set()
        except WINDOW_ERRORS:
            return

    def click(self, x, y, button, pressed, injected=False):
        if not injected and button.name in BUTTONS and button.name in self.buttons:
            self.capture(button.name, pressed, x, y)

    def scroll(self, x, y, dx, dy, injected=False):
        if not injected and "wheel" in self.buttons:
            if dx:
                self.capture("horizontal", dx, x, y)
            if dy:
                self.capture("vertical", dy, x, y)

    def report(self, status):
        stats = {t.window.hwnd: (t.status, t.sent, t.errors) for t in self.targets}
        self.progress.emit(status, stats, self.dispatch_ms)

    def run(self):
        try:
            with mouse.Listener(on_click=self.click, on_scroll=self.scroll) as listener:
                last_report = 0
                while not self.stop.is_set():
                    try:
                        event = self.events.get(timeout=0.04)
                    except Empty:
                        event = None
                    if self.stop.is_set():
                        break
                    if not listener.is_alive():
                        raise RuntimeError("鼠标监听已中断。")
                    if not self.source.valid():
                        raise RuntimeError("主窗口已关闭，请重新选择。")
                    paused = self.paused.is_set()
                    active = not paused and self.foreground()
                    if not active:
                        for target in self.targets:
                            target.release_all()
                    elif event:
                        stamp, *args = event
                        if time.monotonic() - stamp > 0.5:
                            raise RuntimeError("点击积压，已停止同步。")
                        for target in self.targets:
                            if self.stop.is_set() or self.paused.is_set() or not self.foreground():
                                break
                            target.send(*args)
                        self.dispatch_ms = (time.monotonic() - stamp) * 1000
                    now = time.monotonic()
                    if now - last_report >= 0.2:
                        last_report = now
                        if not sum(t.check() for t in self.targets):
                            raise RuntimeError("跟随窗口均已失效，请重新选择。")
                        self.report("已暂停" if paused else "同步中" if active else "等待主窗口置前")
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
        finally:
            self.stop.set()
            for target in self.targets:
                target.release_all()
            self.report("已停止")
