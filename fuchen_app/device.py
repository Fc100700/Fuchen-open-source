"""Fuchen HID 3 串口协议。Runtime 每次只把连接交给一个工作线程。"""

import struct
import time
import zlib
from contextlib import suppress

from .hid_keys import (
    BUTTON_BITS,
    KEYS,
    MEDIA_USAGE,
    MOUSE,
    MOUSE_BITS,
    USAGE,
    key_names,
)
from .scripts import position

EVENT = struct.Struct("<IBBhh")
DOWN, UP, POINTER, WHEEL, BUTTONS, MEDIA = range(1, 7)
BLOCK = 64
V3 = "PONG FUCHEN 3"
LEGACY = ("PONG S3HID 2", "PONG S3HID")
ERRORS = {
    "ERR UNDERRUN": "设备缓冲已耗尽，请降低回放速度或检查连接。",
    "ERR LINK": "通信中断，设备已停止回放。",
    "ERR CRC": "数据块校验失败，请检查连接。",
    "ERR HID": "USB HID 报告发送失败，请检查原生 USB 接口。",
    "ERR RANGE": "缓冲区或数据块序号异常。",
}


def axis(pixel, length):
    """取像素中心，避免量化后落到相邻像素。"""
    return min(32767, max(0, int((pixel + 0.5) * 32768 / length)))


def key_usage(info):
    vk = info["code"]
    if not vk and len(info["name"]) == 1:
        c = info["name"].upper()
        if c.isascii() and c.isalnum() and len(c) == 1:
            vk = ord(c)
    if vk not in USAGE:
        raise ValueError(f"固件不支持按键 {info['name']}（VK {vk}）")
    return USAGE[vk]


def compile_events(script, options, screen, area=None, cancelled=None):
    """先验证整份脚本，再允许输出。对累计时间舍入，避免倍速时逐条舍入漂移。"""
    area = area or screen
    stop_code = {"Esc": 27, "End": 35}.get(options.stop)
    if stop_code is None:
        stop_code = 0x6F + int(options.stop[1:])
    held, buttons, media = set(), 0, 0
    result = bytearray()
    elapsed = previous = 0
    for index, event in enumerate(script.records, 1):
        if cancelled and index % 512 == 0 and cancelled.is_set():
            return b""
        action, info = event["action"], event["details"]
        elapsed += event["interval"]
        at = round(elapsed / options.speed)
        delay = at - previous
        previous = at
        try:
            if event["type"] == "keyboard" and info["code"] in MEDIA_USAGE:
                usage = MEDIA_USAGE[info["code"]]
                if action == "down":
                    if media and media != usage:
                        raise ValueError("同时按下多个媒体键")
                    media = usage
                elif media == usage:
                    media = 0
                result.extend(EVENT.pack(delay, MEDIA, media, 0, 0))
            elif event["type"] == "keyboard":
                key = key_usage(info)
                if key == USAGE[stop_code] and action == "down":
                    raise ValueError(f"脚本会按下停止键 {options.stop}，请更换停止按键")
                if action == "down":
                    held.add(key)
                    if sum(k < 224 for k in held) > 6:
                        raise ValueError("同时按下的普通键超过 6 个")
                else:
                    held.discard(key)
                result.extend(EVENT.pack(delay, DOWN if action == "down" else UP, key, 0, 0))
            elif action == "scroll":
                dx, dy = info["dx"], info["dy"]
                while True:
                    x, y = (min(127, max(-127, n)) for n in (dx, dy))
                    result.extend(EVENT.pack(delay, WHEEL, 0, x, y))
                    dx, dy, delay = dx - x, dy - y, 0
                    if not dx and not dy:
                        break
            else:
                if action != "move":
                    bit = BUTTON_BITS[info["button"]]
                    buttons = buttons | bit if action == "down" else buttons & ~bit
                x, y = position(info, script.screen, screen)
                x, y = x - area["left"], y - area["top"]
                if not (0 <= x < area["width"] and 0 <= y < area["height"]):
                    raise ValueError("坐标超出设备映射屏幕，请在设备管理中测试定位")
                result.extend(
                    EVENT.pack(
                        delay, POINTER, buttons, axis(x, area["width"]), axis(y, area["height"])
                    )
                )
            if len(result) > EVENT.size * 10_000_000:
                raise ValueError("动作数量超过设备协议上限")
        except ValueError as exc:
            raise ValueError(f"第 {index} 步{exc}。") from exc
    return bytes(result)


class Board:
    def __init__(self):
        self.port = None
        self.version = ""
        self.keyboard = False
        self.mapping = None
        self.buttons = 0

    @property
    def name(self):
        port = self.port
        return port.port if port is not None else ""

    @property
    def modern(self):
        return self.version == V3

    @property
    def description(self):
        if not self.name:
            return "ESP32 未连接"
        if self.modern:
            return f"{self.name}  ·  Fuchen HID 3"
        return f"{self.name}  ·  S3HID " + ("键鼠" if self.keyboard else "仅鼠标")

    def connect(self, name):
        import serial

        self.close()
        try:
            self.port = serial.Serial(name, 921600, timeout=0.45, write_timeout=0.3)
            time.sleep(0.25)
            self.port.reset_input_buffer()
            version = self.exchange("PING")
            if version == V3:
                self.keyboard = True
            elif version in LEGACY:
                probe = self.exchange("UP ?")
                if probe not in ("ERR KEY", "ERR COMMAND"):
                    raise RuntimeError("无法识别旧固件支持的按键。")
                self.keyboard = probe == "ERR KEY"
            else:
                raise RuntimeError("未识别到 Fuchen HID 或 S3HID，请核对串口和固件。")
            self.version = version
            self.release()
        except Exception:
            self.close()
            raise

    def close(self):
        if self.port is not None:
            if self.version:
                with suppress(OSError, RuntimeError):
                    self.release()
            if self.port is not None:
                self._drop()

    def _drop(self):
        port, self.port = self.port, None
        self.version, self.keyboard, self.mapping, self.buttons = "", False, None, 0
        if port is not None:
            with suppress(OSError):
                port.close()

    def exchange(self, command):
        if self.port is None:
            raise RuntimeError("请在设备管理中连接 ESP32。")
        data = command.encode("ascii") + b"\n"
        try:
            if self.port.write(data) != len(data):
                raise OSError("串口写入不完整")
            raw = self.port.read_until(b"\n", 96)
            if not raw.endswith(b"\n"):
                raise OSError("设备应答超时")
            reply = raw.strip().decode("ascii")
        except (OSError, UnicodeError) as exc:
            self._drop()  # DTR drops. A late reply must never be reused by a later task.
            raise RuntimeError(f"ESP32 通信失败，已断开。{exc}") from exc
        return reply

    def check(self, command, expected="OK"):
        reply = self.exchange(command)
        if reply != expected:
            raise RuntimeError(ERRORS.get(reply, f"设备应答异常（{reply[:60]}）。"))

    def ping(self):
        self.check("PING", self.version)

    def release(self):
        self.check("STOP" if self.modern else "RELEASE")
        self.buttons = 0

    def immediate(self, op, value=0, x=0, y=0):
        if not self.modern:
            raise ValueError("此操作需要 Fuchen HID 3 固件。")
        self.check("NOW " + EVENT.pack(0, op, value, x, y).hex())

    def validate_target(self, keys):
        if not self.name:
            raise ValueError("请先在设备管理中连接 ESP32。")
        for vk in keys:
            if not self.modern and (not KEYS[vk][1] or (vk not in MOUSE and not self.keyboard)):
                raise ValueError(f"旧固件无法输出{key_names([vk])}，请升级至 Fuchen HID 3。")

    def key(self, vk, pressed):
        if not self.modern:
            op = ("M" if vk in MOUSE else "") + ("DOWN" if pressed else "UP")
            self.check(f"{op} {KEYS[vk][1]}")
        elif vk in MEDIA_USAGE:
            self.immediate(MEDIA, MEDIA_USAGE[vk] if pressed else 0)
        elif vk in MOUSE:
            bit = MOUSE_BITS[vk]
            self.buttons = self.buttons | bit if pressed else self.buttons & ~bit
            self.immediate(BUTTONS, self.buttons)
        else:
            self.immediate(DOWN if pressed else UP, USAGE[vk])

    def play(self, events, stop, alive):
        """每次传 64 条，满队列启动，按已执行的数量补充。短脚本整段预载。"""
        total = len(events) // EVENT.size
        capacity = 2048
        if not self.modern or not total or len(events) % EVENT.size:
            raise ValueError("需要 Fuchen HID 3 和有效的回放数据。")
        sent = played = 0
        started = False
        try:
            self.check(f"BEGIN {total}", f"READY {capacity}")
            while not stop.is_set():
                if not alive():
                    raise RuntimeError("停止键不可用，已结束回放。")
                available = capacity - (sent - played)
                n = min(BLOCK, total - sent)
                if n and available >= n:
                    raw = events[sent * EVENT.size : (sent + n) * EVENT.size]
                    self.check(f"BLOCK {sent} {zlib.crc32(raw)} {raw.hex()}", f"OK {sent + n}")
                    sent += n
                    continue
                if not started:
                    self.check("START")
                    started = True
                if stop.wait(0.035 if sent < total else 0.018):
                    break
                status = self.exchange("STATUS")
                if status == f"DONE {total}" and sent == total:
                    return
                word, _, count = status.partition(" ")
                if word != "RUN" or not count.isdigit() or not played <= int(count) < sent:
                    raise RuntimeError(ERRORS.get(status, f"回放状态异常（{status[:60]}）。"))
                played = int(count)
        finally:
            if self.name:
                self.release()
