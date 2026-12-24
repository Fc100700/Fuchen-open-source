"""主线程的全局快捷键、定时连点和统一任务状态。"""

import ctypes
from ctypes.wintypes import MSG
from enum import Enum

from pynput import mouse
from PyQt5.QtCore import QAbstractNativeEventFilter, QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication

from .device import Board
from .hid_keys import conflicts, key_error
from .repeat import Repeater
from .scripts import BUTTONS


class State(Enum):
    IDLE = "未启用"
    ARMED = "等待"
    CLICKING = "连点中"
    TASK = "任务中"
    DEVICE = "设备操作中"
    PICKING = "实时查看中"
    SYNC = "同步器已启用"


class Hotkeys(QAbstractNativeEventFilter):
    """通过操作系统注册指定功能键，不对空闲桌面安装键盘监听。"""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.bindings = {}
        self.seq = 0x2000
        QApplication.instance().installNativeEventFilter(self)

    def bind(self, action, key):
        if not key:
            return
        self.seq = self.seq % 0xB000 + 1
        vk = 0x1B if key == "Esc" else 0x70 + int(key[1:]) - 1
        if not ctypes.windll.user32.RegisterHotKey(None, self.seq, 0x4000, vk):
            raise ValueError(f"{key} 已被系统或其他程序占用，请更换快捷键。")
        self.bindings[self.seq] = action

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in self.bindings:
                self.callback(self.bindings[msg.wParam])
                return True, 0
        return False, 0

    def clear(self):
        for key in self.bindings:
            ctypes.windll.user32.UnregisterHotKey(None, key)
        self.bindings.clear()

    def close(self):
        self.clear()
        QApplication.instance().removeNativeEventFilter(self)


class Runtime(QObject):
    changed = pyqtSignal()
    counts = pyqtSignal(int, int, int)
    requested = pyqtSignal(str)
    failed = pyqtSignal(str)
    finished = pyqtSignal(object)
    phase = pyqtSignal(str, int)

    def __init__(self, prefs, keys_factory=Hotkeys):
        super().__init__()
        self.prefs = prefs
        self.board = Board()
        self.repeater = None
        self.synchronizer = None
        self.state = State.IDLE
        self.job = None
        self.keys = keys_factory(self._key)
        self.timer = QTimer(self, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self._click)
        self.pointer = None

    def bind_idle(self):
        if self.state != State.IDLE:
            return
        self.keys.clear()
        for mode, key in (("录制", self.prefs.record_key), ("回放", self.prefs.play_key)):
            try:
                self.keys.bind(mode, key)
            except ValueError as exc:
                self.failed.emit(str(exc))

    def _key(self, mode):
        if mode == "暂停同步":
            self.pause_sync()
        elif mode == "停止同步":
            self.stop_sync()
        elif mode == "连点":
            if self.state == State.ARMED:
                self.state = State.CLICKING
                if self.repeater:
                    self.repeater.enabled.set()
                else:
                    self.timer.start(round(self.prefs.interval * 1000))
            elif self.state == State.CLICKING:
                self.timer.stop()
                if self.repeater:
                    self.repeater.enabled.clear()
                self.state = State.ARMED
            self.changed.emit()
        elif self.state == State.IDLE and QApplication.activeModalWidget() is None:
            self.requested.emit(mode)

    def _click(self):
        if self.state == State.CLICKING:
            try:
                self.pointer.click(mouse.Button[BUTTONS[self.prefs.click_button]])
            except Exception as exc:
                self.disable()
                self.failed.emit(str(exc))

    def enable(self):
        if self.state != State.IDLE:
            return False
        self.keys.clear()
        try:
            p = self.prefs
            target = p.target or [(1, 4, 2)[p.click_button]]
            trigger = p.trigger if p.hold else [0x6F + int(p.click_key[1:])]
            invalid = key_error(target) or key_error(trigger, False)
            if invalid or conflicts(trigger, target):
                raise ValueError(invalid or "触发键与目标键重复，请重新选择。")
            if p.click_hardware:
                self.board.validate_target(target)
            if not p.hold:
                self.keys.bind("连点", p.click_key)
            if p.click_hardware or p.target or p.hold:
                worker = Repeater(
                    self.board if p.click_hardware else None,
                    trigger if p.hold else [],
                    target,
                    p.interval,
                )
                worker.active.connect(self._active)
                worker.counts.connect(self.counts)
                worker.finished.connect(self._repeat_done)
                self.repeater = worker
                worker.start()
            else:
                self.pointer = mouse.Controller()
        except Exception as exc:
            self.bind_idle()
            self.failed.emit(str(exc))
            return False
        self.state = State.ARMED
        self.changed.emit()
        return True

    def _active(self, active):
        if self.sender() is self.repeater and not self.repeater.stop.is_set():
            self.state = State.CLICKING if active else State.ARMED
            self.changed.emit()

    def _repeat_done(self):
        worker = self.sender()
        if worker is self.repeater:
            self.repeater = None
            self.disable()
            if worker.error:
                self.failed.emit(worker.error)
        worker.deleteLater()

    def disable(self):
        if self.state in (State.ARMED, State.CLICKING):
            if self.repeater:
                self.repeater.stop.set()
                self.keys.clear()
                return
            self.timer.stop()
            self.pointer = None
            self.state = State.IDLE
            self.bind_idle()
            self.changed.emit()

    def begin_sync(self, worker, key):
        if self.state != State.IDLE:
            return False
        self.keys.clear()
        try:
            self.keys.bind("暂停同步", key)
            self.keys.bind("停止同步", "Esc")
        except ValueError as exc:
            self.bind_idle()
            self.failed.emit(str(exc))
            return False
        self.state = State.SYNC
        self.synchronizer = worker
        worker.finished.connect(self._sync_done)
        self.changed.emit()
        worker.start()
        return True

    def pause_sync(self):
        worker = self.synchronizer
        if worker and not worker.stop.is_set():
            if worker.paused.is_set():
                worker.paused.clear()
            else:
                worker.paused.set()
            self.changed.emit()

    def stop_sync(self):
        if self.synchronizer:
            self.synchronizer.stop.set()
            self.keys.clear()
            self.changed.emit()

    def _sync_done(self):
        worker = self.sender()
        if worker is None:
            return
        if worker is self.synchronizer:
            self.synchronizer = None
            self.state = State.IDLE
            self.bind_idle()
            self.changed.emit()
            if worker.error:
                self.failed.emit(worker.error)
        worker.deleteLater()

    def begin_device(self):
        if self.state != State.IDLE:
            return False
        self.keys.clear()
        self.state = State.DEVICE
        self.changed.emit()
        return True

    def end_device(self):
        if self.state == State.DEVICE:
            self.state = State.IDLE
            self.bind_idle()
            self.changed.emit()

    def begin_pick(self):
        if self.state != State.IDLE:
            return False
        self.keys.clear()
        self.state = State.PICKING
        self.changed.emit()
        return True

    def end_pick(self):
        if self.state == State.PICKING:
            self.state = State.IDLE
            self.bind_idle()
            self.changed.emit()

    def start(self, job):
        if self.state != State.IDLE:
            return False
        self.keys.clear()
        self.state = State.TASK
        self.job = job
        job.phase.connect(self.phase)
        job.finished.connect(self._finish)
        self.changed.emit()
        job.start()
        return True

    def _finish(self):
        job, self.job = self.job, None
        self.state = State.IDLE
        self.bind_idle()
        self.changed.emit()
        self.finished.emit(job)
        job.deleteLater()

    def shutdown(self):
        self.timer.stop()
        self.pointer = None
        self.keys.close()
        if self.synchronizer is not None:
            worker, self.synchronizer = self.synchronizer, None
            worker.stop.set()
            worker.wait()
        if self.repeater is not None:
            worker, self.repeater = self.repeater, None
            worker.stop.set()
            worker.wait()
        if self.job is not None:
            self.job.stop.set()
            self.job.wait()
        self.board.close()
