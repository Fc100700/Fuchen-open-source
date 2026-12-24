"""Fuchen 第 2 版 JSON 脚本格式、校验与文件管理。"""

import json
import math
import os
import time
from dataclasses import dataclass
from datetime import date
from hashlib import file_digest, sha256
from pathlib import Path

from .config_store import Playback, local_path, write_json

BUTTONS = ("left", "middle", "right", "x1", "x2")
BUTTON_NAMES = dict(zip(BUTTONS, ("左键", "中键", "右键", "侧键 1", "侧键 2")))
MAX_BYTES = 64 * 1024 * 1024


def number(value, low=-(10**7), high=10**7):
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)


def valid_event(event):
    if not isinstance(event, dict) or not number(event.get("interval"), 0, 86400000):
        return False
    info = event.get("details")
    action = event.get("action")
    if not isinstance(info, dict):
        return False
    if event.get("type") == "keyboard":
        name, code = info.get("name"), info.get("code")
        return (
            action in ("down", "up")
            and isinstance(name, str)
            and len(name) <= 64
            and type(code) is int
            and 0 <= code <= 255
            and (code > 0 or bool(name))
        )
    if event.get("type") != "mouse":
        return False
    if action == "scroll":
        return all(type(info.get(k)) is int and abs(info[k]) <= 10000 for k in ("dx", "dy"))
    if action != "move" and (action not in ("down", "up") or info.get("button") not in BUTTONS):
        return False
    return all(number(info.get(k)) for k in ("x", "y")) and all(
        number(info.get(k), -10, 10) for k in ("rx", "ry")
    )


@dataclass
class Script:
    path: Path
    records: list
    screen: dict
    digest: str

    @property
    def seconds(self):
        return sum(row["interval"] for row in self.records) / 1000

    @property
    def resolution(self):
        return f"{self.screen['width']} × {self.screen['height']}"

    @classmethod
    def read(cls, path):
        path = local_path(path)
        if path.suffix.lower() != ".json":
            raise ValueError("请选择 Fuchen 的 JSON 脚本。")
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("脚本超过 64 MB，无法载入。")
        raw = path.read_bytes()
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise ValueError("脚本不是有效的 JSON 文件。") from exc
        meta = data.get("meta") if isinstance(data, dict) else None
        if not isinstance(meta, dict) or meta.get("version") != 2:
            raise ValueError("需要使用第 2 版格式的 Fuchen 脚本。")
        screen = meta.get("screen")
        if not (
            isinstance(screen, dict)
            and screen.get("coordinate_system") == "virtual_screen"
            and all(
                type(screen.get(k)) is int and number(screen[k])
                for k in ("left", "top", "width", "height")
            )
            and screen["width"] > 0
            and screen["height"] > 0
        ):
            raise ValueError("录制屏幕信息不完整。")
        events = data.get("records")
        if not isinstance(events, list) or not events:
            raise ValueError("脚本没有操作记录。")
        for i, event in enumerate(events, 1):
            if not valid_event(event):
                raise ValueError(f"第 {i} 步格式错误，请检查动作、坐标或按键。")
        return cls(path, events, screen, sha256(raw).hexdigest())

    def payload(self):
        return {"meta": {"version": 2, "screen": self.screen}, "records": self.records}

    def unchanged(self):
        path = local_path(self.path)
        if path.stat().st_size > MAX_BYTES:
            return False
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest() == self.digest


def describe(event):
    action, info = event["action"], event["details"]
    verb = "按下" if action == "down" else "松开"
    if event["type"] == "keyboard":
        code = info["code"]
        return f"键盘{verb}", (info["name"] + (f"  ·  VK {code}" if code else ""))
    if action == "scroll":
        return "滚动", f"水平 {info['dx']}，垂直 {info['dy']}"
    name = "移动鼠标" if action == "move" else BUTTON_NAMES[info["button"]] + verb
    return name, f"({info['x']}, {info['y']})  ·  {info['rx']:.1%}, {info['ry']:.1%}"


def position(info, original, target):
    """同分辨率保留原像素。多屏布局变化时优先按录制的虚拟桌面比例映射。"""
    point = []
    for axis, edge, extent in (("x", "left", "width"), ("y", "top", "height")):
        start, length = target[edge], target[extent]
        value = (
            info[axis]
            if (start, length) == (original[edge], original[extent])
            else start + info["r" + axis] * length
        )
        point.append(min(start + length - 1, max(start, round(value))))
    return tuple(point)


def clean_name(name):
    name = name.strip()
    if (
        not name
        or len(name) > 150
        or name.endswith(".")
        or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
        or os.path.isreserved(name)
    ):
        raise ValueError("请输入合法的本地文件名。")
    return name


def save_unique(folder, payload, title=None):
    if not payload.get("records"):
        raise ValueError("没有录到操作，不创建空文件。")
    folder = local_path(folder)
    base = clean_name(title) if title else date.today().isoformat()
    for i in range(1, 10001):
        name = (base if i == 1 else f"{base} ({i})") if title else f"{base}-{i:02}"
        path = folder / f"{name}.json"
        try:
            write_json(path, payload)
            return path
        except FileExistsError:
            continue
    raise FileExistsError("同名文件过多，请选择其他名称。")


class Library:
    def __init__(self, store):
        self.store = store
        self.prefs = store.prefs
        self.entries = []
        self._cache = {}

    def refresh(self):
        entries, cache = [], {}
        folder = self.store.folder
        if folder.exists():
            for item in folder.iterdir():
                if item.suffix.lower() != ".json":
                    continue
                try:
                    item = local_path(item)
                    st = item.stat()
                    stamp = (st.st_mtime_ns, st.st_size)
                    if self._cache.get(item) != stamp:
                        Script.read(item)
                    cache[item] = stamp
                    entries.append((item, max(st.st_mtime, self.prefs.history.get(item.name, 0))))
                except (OSError, ValueError):
                    continue
        self._cache = cache
        self.entries = sorted(entries, key=lambda pair: pair[1], reverse=True)

    def touch(self, path):
        self.prefs.history[path.name] = time.time()

    def options(self, path):
        if path.name not in self.prefs.options:
            return Playback(hardware=self.prefs.default_hardware)
        return Playback.parse(self.prefs.options[path.name])

    def needs_review(self, script):
        return self.prefs.reviewed.get(script.path.name) != script.digest

    def approve(self, script):
        self.prefs.reviewed[script.path.name] = script.digest

    def rename(self, path, title):
        local_path(path)
        new = path.with_name(clean_name(title) + path.suffix)
        if str(new) == str(path):
            return path
        if new.exists() and new != path:
            raise FileExistsError("该名称已存在，请换一个。")
        path.rename(new)
        for index in (self.prefs.history, self.prefs.reviewed, self.prefs.options):
            if path.name in index:
                index[new.name] = index.pop(path.name)
        return new
