"""本机路径校验、原子写入和 Fuchen 偏好。"""

import ctypes
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ROOT = ASSETS.parent
FUNCTION_KEYS = tuple(f"F{i}" for i in range(1, 12))  # F12 由 Windows 保留，不能全局注册
STOP_KEYS = ("Esc", "End", *FUNCTION_KEYS, "F12")
SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)


def local_path(path):
    """在探测文件前拒绝 UNC、设备名、映射网络驱动器和重定向到远程的目录。"""
    value = Path(os.path.abspath(path))
    if sys.platform == "win32":
        if (
            len(value.drive) != 2
            or value.drive[1] != ":"
            or os.path.isreserved(value)
            or ctypes.windll.kernel32.GetDriveTypeW(value.anchor) == 4
        ):
            raise ValueError("请选择本机磁盘上的文件或目录。")
        for part in (*reversed(value.parents), value):
            if part.is_symlink() or part.is_junction():
                raise ValueError("请选择本机实际目录，不支持符号链接或目录联接。")
    return value


def write_json(path, data, *, replace=False):
    """在目标目录写临时文件，写完才发布。默认同名绝不覆盖。"""
    path = local_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    )
    temp = Path(out.name)
    try:
        with out as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temp, path)
        elif os.name == "nt":
            os.rename(temp, path)  # Windows 下目标存在则失败
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def bounded(value, minimum, maximum, default):
    if type(value) is type(default) and minimum <= value <= maximum:
        return value
    return default


@dataclass
class Playback:
    count: int = 1
    speed: float = 1.0
    delay: int = 2
    stop: str = "Esc"
    hardware: bool = False

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict):
            return cls()
        return cls(
            bounded(raw.get("count"), 1, 9999, 1),
            raw["speed"] if raw.get("speed") in SPEEDS else 1.0,
            bounded(raw.get("delay"), 0, 60, 2),
            raw["stop"] if raw.get("stop") in STOP_KEYS else "Esc",
            raw.get("hardware") is True,
        )


@dataclass
class Settings:
    version: int = 2
    agreement_version: str = ""
    folder: str = ""
    countdown: int = 3
    sound: bool = True
    dark: bool = False
    tray: bool = False
    guide: bool = True
    click_key: str = "F8"
    record_key: str = ""
    play_key: str = ""
    click_button: int = 0
    interval: float = 0.1
    last_port: str = ""
    click_hardware: bool = False
    default_hardware: bool = False
    hold: bool = False
    trigger: list = field(default_factory=lambda: [0x91])
    target: list = field(default_factory=list)
    history: dict = field(default_factory=dict)
    options: dict = field(default_factory=dict)
    reviewed: dict = field(default_factory=dict)

    @classmethod
    def parse(cls, raw):
        s = cls()
        if not isinstance(raw, dict) or raw.get("version") != 2:
            return s
        if isinstance(raw.get("agreement_version"), str):
            s.agreement_version = raw["agreement_version"]
        for key in ("sound", "dark", "tray", "guide", "click_hardware", "default_hardware", "hold"):
            if isinstance(raw.get(key), bool):
                setattr(s, key, raw[key])
        from .hid_keys import key_error, ordered_keys

        for field_name in ("trigger", "target"):
            keys = raw.get(field_name)
            if isinstance(keys, list) and not key_error(keys, field_name == "target"):
                setattr(s, field_name, list(ordered_keys(keys)))
        port = raw.get("last_port")
        if isinstance(port, str) and port.startswith("COM") and port[3:].isdigit():
            s.last_port = port
        s.countdown = bounded(raw.get("countdown"), 0, 60, 3)
        s.click_button = bounded(raw.get("click_button"), 0, 2, 0)
        s.interval = bounded(raw.get("interval"), 0.01, 3600, 0.1)
        if isinstance(raw.get("folder"), str) and Path(raw["folder"]).is_absolute():
            s.folder = str(local_path(raw["folder"]))
        for key in ("click_key", "record_key", "play_key"):
            if raw.get(key) in FUNCTION_KEYS:
                setattr(s, key, raw[key])
        if s.record_key == s.click_key:
            s.record_key = ""
        if s.play_key in (s.click_key, s.record_key):
            s.play_key = ""
        for key in ("history", "options", "reviewed"):
            entries = raw.get(key)
            if not isinstance(entries, dict):
                continue
            for name, value in entries.items():
                if not name or Path(name).name != name or not name.lower().endswith(".json"):
                    continue
                if key == "history" and type(value) in (int, float) and 0 < value < 32503680000:
                    s.history[name] = value
                if key == "options":
                    s.options[name] = asdict(Playback.parse(value))
                if (
                    key == "reviewed"
                    and isinstance(value, str)
                    and len(value) == 64
                    and all(ch in "0123456789abcdef" for ch in value)
                ):
                    s.reviewed[name] = value
        return s

    def clear_history(self):
        self.history.clear()
        self.options.clear()
        self.reviewed.clear()


class Store:
    def __init__(self, root=ROOT):
        self.root = local_path(root)
        self.path = self.root / "fuchen.json"
        self.warning = ""
        self.prefs = Settings()
        try:
            source = local_path(self.path)
            if source.exists():
                raw = json.loads(source.read_text(encoding="utf-8-sig"))
                self.prefs = Settings.parse(raw)
        except (OSError, ValueError, RecursionError) as exc:
            self.warning = f"设置读取失败，已使用默认值。{exc}"

    @property
    def folder(self):
        return local_path(self.prefs.folder or self.root / "scripts")

    def save(self):
        write_json(self.path, asdict(self.prefs), replace=True)
