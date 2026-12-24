"""Windows VK 与 HID Usage。旧版 S3HID 只有少量按键名称。"""

import string

MOUSE = {
    0x01: ("左键", "left"),
    0x02: ("右键", "right"),
    0x04: ("中键", "middle"),
    0x05: ("侧键 1", None),
    0x06: ("侧键 2", None),
}
KEYBOARD = {
    **{ord(k): (k, k.lower()) for k in string.ascii_uppercase + string.digits},
    0x20: ("空格 Space", "space"),
    0x0D: ("回车 Enter", "enter"),
    0x1B: ("Esc", "esc"),
    0x09: ("Tab", "tab"),
    0x08: ("退格 Backspace", "backspace"),
    0x11: ("Ctrl", "ctrl"),
    0x10: ("Shift", "shift"),
    0x12: ("Alt", "alt"),
    0x5B: ("左 Win", None),
    0x5C: ("右 Win", None),
    0x25: ("方向键 ←", "left"),
    0x26: ("方向键 ↑", "up"),
    0x27: ("方向键 →", "right"),
    0x28: ("方向键 ↓", "down"),
    **{0x70 + i: (f"F{i + 1}", None) for i in range(24)},
    0x91: ("Scroll Lock", None),
    0x14: ("Caps Lock", None),
    0x90: ("Num Lock", None),
    0x2D: ("Insert", None),
    0x2E: ("Delete", None),
    0x24: ("Home", None),
    0x23: ("End", None),
    0x21: ("Page Up", None),
    0x22: ("Page Down", None),
    0x13: ("Pause", None),
    0x2C: ("Print Screen", None),
    **{0x60 + i: (f"小键盘 {i}", None) for i in range(10)},
    0x6A: ("小键盘 *", None),
    0x6B: ("小键盘 +", None),
    0x6D: ("小键盘 -", None),
    0x6E: ("小键盘 .", None),
    0x6F: ("小键盘 /", None),
    0xBA: (";", None),
    0xBB: ("=", None),
    0xBC: (",", None),
    0xBD: ("-", None),
    0xBE: (".", None),
    0xBF: ("/", None),
    0xC0: (chr(96), None),
    0xDB: ("[", None),
    0xDC: ("\\", None),
    0xDD: ("]", None),
    0xDE: ("'", None),
}

KEYBOARD.update(
    {
        0xA0: ("左 Shift", "shift"),
        0xA1: ("右 Shift", None),
        0xA2: ("左 Ctrl", "ctrl"),
        0xA3: ("右 Ctrl", None),
        0xA4: ("左 Alt", "alt"),
        0xA5: ("右 Alt", None),
        0x5D: ("菜单", None),
        0xE2: ("ISO 反斜杠", None),
    }
)
MEDIA_USAGE = {0xAD: 0xE2, 0xAE: 0xEA, 0xAF: 0xE9, 0xB0: 0xB5, 0xB1: 0xB6, 0xB2: 0xB7, 0xB3: 0xCD}
MEDIA_NAMES = ("静音", "减小音量", "增大音量", "下一首", "上一首", "停止播放", "播放 / 暂停")
KEYS = {**KEYBOARD, **MOUSE, **{vk: (name, None) for vk, name in zip(MEDIA_USAGE, MEDIA_NAMES)}}
MODIFIERS = (0x11, 0x12, 0x10, 0x5B, 0x5C, *range(0xA0, 0xA6))
MOUSE_BITS = {1: 1, 2: 2, 4: 4, 5: 8, 6: 16}
BUTTON_BITS = dict(left=1, right=2, middle=4, x1=8, x2=16)
USAGE = {
    **{ord(c): 4 + i for i, c in enumerate(string.ascii_uppercase)},
    **{ord(c): 30 + i for i, c in enumerate("1234567890")},
    **{0x70 + i: 0x3A + i for i in range(12)},
    **{0x7C + i: 0x68 + i for i in range(12)},
    **{0x61 + i: 0x59 + i for i in range(9)},
    0x0D: 40,
    0x1B: 41,
    0x08: 42,
    0x09: 43,
    0x20: 44,
    0xBD: 45,
    0xBB: 46,
    0xDB: 47,
    0xDD: 48,
    0xDC: 49,
    0xBA: 51,
    0xDE: 52,
    0xC0: 53,
    0xBC: 54,
    0xBE: 55,
    0xBF: 56,
    0x14: 57,
    0x2C: 70,
    0x91: 71,
    0x13: 72,
    0x2D: 73,
    0x24: 74,
    0x21: 75,
    0x2E: 76,
    0x23: 77,
    0x22: 78,
    0x27: 79,
    0x25: 80,
    0x28: 81,
    0x26: 82,
    0x90: 83,
    0x6F: 84,
    0x6A: 85,
    0x6D: 86,
    0x6B: 87,
    0x60: 98,
    0x6E: 99,
    0xE2: 100,
    0x5D: 101,
    0x11: 224,
    0x10: 225,
    0x12: 226,
    0xA2: 224,
    0xA0: 225,
    0xA4: 226,
    0x5B: 227,
    0xA3: 228,
    0xA1: 229,
    0xA5: 230,
    0x5C: 231,
}


def ordered_keys(keys):
    unique = dict.fromkeys(keys)
    return tuple(sorted(unique, key=lambda k: k not in MODIFIERS))


def key_names(keys):
    return " + ".join(("鼠标" if vk in MOUSE else "") + KEYS[vk][0] for vk in keys)


def key_error(keys, target=True):
    if not keys or any(type(vk) is not int or vk not in KEYS for vk in keys):
        return "无法识别此按键，请重新录入。"
    if len(keys) != len(set(keys)):
        return "按键重复，请重新录入。"
    if target and sum(vk in MEDIA_USAGE for vk in keys) > 1:
        return "目标组合最多含一个媒体键。"
    if target and sum(vk in KEYBOARD and vk not in MODIFIERS for vk in keys) > 6:
        return "目标组合最多含 6 个普通键。"
    return ""


def conflicts(trigger, target):
    # Windows generic Ctrl/Shift/Alt also match either physical side.
    def family(vk):
        return 0x10 + (vk - 0xA0) // 2 if 0xA0 <= vk <= 0xA5 else vk

    return bool(set(map(family, trigger)).intersection(map(family, target)))
