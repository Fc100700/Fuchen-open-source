"""只在用户启动任务后监听输入。回放中断时释放本任务按住的按键。"""

import threading
import time
from contextlib import ExitStack
from math import ceil

import win32api
from pynput import keyboard, mouse
from PyQt5.QtCore import QThread, pyqtSignal

from .config_store import Playback
from .device import POINTER, compile_events
from .scripts import BUTTONS, position

MAX_SCHEDULE_LATENESS = 5  # 睡眠唤醒或系统时钟前跳时，不补跑过期任务。


def virtual_screen():
    left, top, width, height = (win32api.GetSystemMetrics(n) for n in (76, 77, 78, 79))
    return dict(
        left=left,
        top=top,
        width=max(1, width),
        height=max(1, height),
        coordinate_system="virtual_screen",
    )


def primary_screen():
    return dict(
        left=0,
        top=0,
        width=win32api.GetSystemMetrics(0),
        height=win32api.GetSystemMetrics(1),
        coordinate_system="virtual_screen",
    )


def test_mapping(board):
    """只移动光标。用两个内部点识别 Windows 为此 HID 分配的区域。"""
    screen, primary = virtual_screen(), primary_screen()
    board.mapping = None
    choices = [screen, primary]
    try:
        for x, y in ((8192, 20480), (24576, 12288)):
            board.immediate(POINTER, 0, x, y)
            time.sleep(0.12)
            cx, cy = win32api.GetCursorPos()
            choices = [
                area
                for area in choices
                if abs(area["left"] + x * area["width"] / 32768 - cx) <= 3
                and abs(area["top"] + y * area["height"] / 32768 - cy) <= 3
            ]
    finally:
        if board.name:
            board.release()
    if not choices:
        raise ValueError("未能确认落点，请勿移动鼠标，重新测试。")
    board.mapping = (screen, primary, choices[0])
    return "定位通过，覆盖" + ("整个桌面。" if choices[0] == screen else "主屏幕。")


def output_area(board, script, screen):
    primary = primary_screen()
    if screen == primary or not any(
        e["type"] == "mouse" and e["action"] != "scroll" for e in script.records
    ):
        return screen
    if not board.mapping or board.mapping[:2] != (screen, primary):
        raise ValueError("检测到多屏布局，请先在设备管理中测试定位。")
    return board.mapping[2]


def event_key(info):
    name, code = info["name"].lower(), info["code"]
    special = keyboard.Key.__members__.get(name)
    if special is not None and (not code or special.value.vk == code):
        return special
    if code:
        return keyboard.KeyCode.from_vk(code)
    if len(name) == 1:
        return keyboard.KeyCode.from_char(name)
    raise ValueError(f"无法识别按键「{name}」。")


class Recorder:
    def __init__(self, screen):
        self.screen = screen
        self.records = []
        self.lock = threading.Lock()
        self.last = self.last_move = time.perf_counter()
        self.last_xy = None

    @property
    def payload(self):
        return {"meta": {"version": 2, "screen": self.screen}, "records": self.records}

    def append(self, kind, action, details):
        with self.lock:
            now = time.perf_counter()
            self.records.append(
                dict(
                    interval=max(0, round((now - self.last) * 1000)),
                    type=kind,
                    action=action,
                    details=details,
                )
            )
            self.last = now

    def coords(self, x, y):
        s = self.screen
        return dict(
            x=x,
            y=y,
            rx=round((x - s["left"]) / s["width"], 6),
            ry=round((y - s["top"]) / s["height"], 6),
        )

    def move(self, x, y):
        now = time.perf_counter()
        if now - self.last_move < 0.012:
            return
        if self.last_xy and max(abs(x - self.last_xy[0]), abs(y - self.last_xy[1])) < 3:
            return
        self.last_xy, self.last_move = (x, y), now
        self.append("mouse", "move", self.coords(x, y))

    def click(self, x, y, button, pressed):
        if button.name in BUTTONS:
            self.last_xy = (x, y)
            self.append(
                "mouse", "down" if pressed else "up", dict(self.coords(x, y), button=button.name)
            )

    def scroll(self, x, y, dx, dy):
        # v2 的滚轮记录没有坐标。首个事件为滚动或移动被采样过滤时补上落点。
        if self.last_xy != (x, y):
            self.last_xy = (x, y)
            self.append("mouse", "move", self.coords(x, y))
        self.append("mouse", "scroll", dict(dx=dx, dy=dy))

    def key(self, key, pressed):
        if key is None:
            return
        if isinstance(key, keyboard.Key):
            name, code = key.name.upper(), key.value.vk
        else:
            name, code = (key.char or "NUMPAD"), key.vk
            if code and 65 <= code <= 90:
                name = chr(code)
        if code or len(name) == 1:
            self.append("keyboard", "down" if pressed else "up", dict(code=code or 0, name=name))


def replay(script, speed, stop, screen, keys, pointer):
    held = []
    try:
        for event in script.records:
            if stop.wait(event["interval"] / (1000 * speed)):
                break
            action, info = event["action"], event["details"]
            if event["type"] == "keyboard":
                device, key = keys, event_key(info)
            else:
                if action == "scroll":
                    pointer.scroll(info["dx"], info["dy"])
                    continue
                pointer.position = position(info, script.screen, screen)
                if action == "move":
                    continue
                device, key = pointer, mouse.Button[info["button"]]
            if action == "down":
                device.press(key)
                if (device, key) not in held:
                    held.append((device, key))
            elif (device, key) in held:
                device.release(key)
                held.remove((device, key))
    finally:
        for device, key in reversed(held):
            device.release(key)


class Task(QThread):
    """倒计时和运行阶段共用一个可取消事件，UI 只在 finished 后读取结果。"""

    phase = pyqtSignal(str, int)

    def __init__(self, mode, *, options=None, script=None, board=None, scheduled_at=None):
        super().__init__()
        if mode not in ("录制", "回放"):
            raise ValueError("未知任务。")
        self.mode = mode
        self.options = options or Playback()
        self.script = script
        self.board = board
        self.scheduled_at = scheduled_at
        self.stop = threading.Event()
        self.error = ""
        self.started_work = False
        self.result = None
        self.recorder = None

    def _pressed(self, key, injected=False):
        if injected:
            return
        if key == keyboard.Key[self.options.stop.lower()] or (
            not self.started_work and key == keyboard.Key.esc
        ):
            self.stop.set()
        elif self.recorder is not None and not self.stop.is_set():
            self.recorder.key(key, True)

    def _released(self, key, injected=False):
        if not injected and self.recorder is not None and not self.stop.is_set():
            self.recorder.key(key, False)

    def _countdown(self):
        if self.scheduled_at is None:
            for remain in range(self.options.delay, 0, -1):
                self.phase.emit("倒计时", remain)
                if self.stop.wait(1):
                    return
            return
        # 预约时间即回放开始时间，准备设备、解析脚本不再叠加固定启动延时。
        while not self.stop.is_set():
            remaining = self.scheduled_at - time.time()
            if remaining <= 0:
                break
            if remaining > self.options.delay + 1:
                raise ValueError("系统时间已改变，请重新预约。")
            self.phase.emit("倒计时", ceil(remaining))
            self.stop.wait(min(remaining, 1))
        if self.stop.is_set():
            return
        if not self.script.unchanged():
            raise ValueError("预约后脚本内容已改变，请重新确认。")
        if time.time() - self.scheduled_at > MAX_SCHEDULE_LATENESS:
            raise ValueError("已错过预约时间，没有补执行。")

    def run(self):
        try:
            with ExitStack() as resources:
                listener = resources.enter_context(
                    keyboard.Listener(on_press=self._pressed, on_release=self._released)
                )
                if self.mode == "回放" and self.options.hardware:
                    if not self.board or not self.board.modern:
                        raise ValueError("硬件回放需要连接 Fuchen HID 3。")
                    self.board.ping()
                    screen = virtual_screen()
                    area = output_area(self.board, self.script, screen)
                    self._events = compile_events(
                        self.script, self.options, screen, area, self.stop
                    )
                    self._layout = screen, primary_screen()
                self._countdown()
                if self.stop.is_set():
                    return
                if not listener.is_alive():
                    raise RuntimeError("停止键不可用，已取消任务。")
                self.started_work = True
                self.phase.emit(self.mode, 1)
                if self.mode == "录制":
                    rec = self.recorder = Recorder(virtual_screen())
                    m = resources.enter_context(
                        mouse.Listener(on_move=rec.move, on_click=rec.click, on_scroll=rec.scroll)
                    )
                    while not self.stop.wait(0.1):
                        if not listener.is_alive() or not m.is_alive():
                            raise RuntimeError("输入监听已中断。")
                else:
                    self._execute(listener)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
        finally:
            if self.recorder is not None:
                self.result = self.recorder.payload
                self.recorder = None

    def _execute(self, listener):
        if not self.options.hardware:
            keys, pointer, screen = keyboard.Controller(), mouse.Controller(), virtual_screen()
        for i in range(self.options.count):
            if self.stop.is_set():
                break
            if not listener.is_alive():
                raise RuntimeError("停止键不可用。")
            if i:
                self.phase.emit(self.mode, i + 1)
            if self.options.hardware:
                if self._layout != (virtual_screen(), primary_screen()):
                    raise ValueError("桌面布局已改变，请重新确认坐标。")
                self.board.play(self._events, self.stop, listener.is_alive)
            else:
                replay(self.script, self.options.speed, self.stop, screen, keys, pointer)
