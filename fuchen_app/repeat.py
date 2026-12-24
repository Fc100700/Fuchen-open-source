"""组合键、按住连发和串口连发。只有启用后才读取触发键状态。"""

import threading
import time

import win32api
from pynput import keyboard, mouse
from PyQt5.QtCore import QThread, pyqtSignal

from .hid_keys import MOUSE, MOUSE_BITS

MOUSE_NAMES = {1: "left", 2: "right", 4: "middle", 8: "x1", 16: "x2"}


class Repeater(QThread):
    active = pyqtSignal(bool)
    counts = pyqtSignal(int, int, int)

    def __init__(self, board, trigger, target, period):
        super().__init__()
        self.board = board
        self.trigger, self.target = tuple(trigger), tuple(target)
        self.period = period
        self.enabled = threading.Event()
        self.stop = threading.Event()
        self.error = ""

    @staticmethod
    def pressed(keys):
        return all(win32api.GetAsyncKeyState(vk) & 0x8000 for vk in keys)

    def send(self, vk, down):
        if self.board is not None:
            self.board.key(vk, down)
            return
        if vk in MOUSE:
            device = self.mouse
            key = mouse.Button[MOUSE_NAMES[MOUSE_BITS[vk]]]
        else:
            device = self.keyboard
            key = keyboard.KeyCode.from_vk(vk)
        (device.press if down else device.release)(key)

    def run(self):
        try:
            if self.board:
                self.board.ping()
                self.board.release()
            else:
                self.keyboard, self.mouse = keyboard.Controller(), mouse.Controller()
            self.repeat()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
        finally:
            if self.board and self.board.name:
                try:
                    self.board.release()
                except Exception as exc:
                    self.error = self.error or str(exc)

    def repeat(self):
        ready = not self.trigger or not self.pressed(self.trigger)
        running = False
        starts = confirmed = detected = 0
        last_io = last_update = due = time.monotonic()
        while not self.stop.is_set():
            now = time.monotonic()
            pressed = self.pressed(self.trigger) if self.trigger else self.enabled.is_set()
            if not pressed:
                ready = True
            if running != (pressed and ready):
                running = pressed and ready
                due = now
                starts += int(running)
                if self.trigger:
                    self.active.emit(running)
                self.counts.emit(starts, confirmed, detected)
            if running and now >= due:
                due = now + self.period
                held = []
                try:
                    for key in self.target:
                        if self.stop.is_set():
                            return
                        self.send(key, True)
                        held.append(key)
                    time.sleep(min(0.020, self.period / 2))
                    detected += int(self.pressed(self.target))
                finally:
                    for key in reversed(held):
                        self.send(key, False)
                confirmed += 1
                last_io = time.monotonic()
                if last_io - last_update >= 0.16 or confirmed == 1:
                    self.counts.emit(starts, confirmed, detected)
                    last_update = last_io
                continue
            if self.board and now - last_io >= 0.45:
                self.board.ping()
                last_io = now
            time.sleep(max(0, min(0.005, due - now)) if running else 0.005)
