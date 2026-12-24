from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..hid_keys import key_error, key_names, ordered_keys

MOUSE_VK = {
    Qt.LeftButton: 1,
    Qt.RightButton: 2,
    Qt.MiddleButton: 4,
    Qt.XButton1: 5,
    Qt.XButton2: 6,
}


def keyboard_vk(event):
    """Windows 的 VK 能区分主键盘数字和小键盘数字，也不受输入法文本影响。"""
    vk = event.nativeVirtualKey()
    scan = event.nativeScanCode()
    if vk == 0x10 and scan:
        return 0xA1 if (scan & 0xFF) == 0x36 else 0xA0
    if vk in (0x11, 0x12) and scan:
        return (0xA2 if vk == 0x11 else 0xA4) + int(bool(scan & 0x100))
    if vk:
        return vk
    # 无原生键码的 Qt 事件。
    key = event.key()
    if event.modifiers() & Qt.KeypadModifier:
        if Qt.Key_0 <= key <= Qt.Key_9:
            return 0x60 + key - Qt.Key_0
        operators = {
            Qt.Key_Asterisk: 0x6A,
            Qt.Key_Plus: 0x6B,
            Qt.Key_Minus: 0x6D,
            Qt.Key_Period: 0x6E,
            Qt.Key_Slash: 0x6F,
        }
        if key in operators:
            return operators[key]
    if Qt.Key_F1 <= key <= Qt.Key_F24:
        return 0x70 + key - Qt.Key_F1
    if Qt.Key_A <= key <= Qt.Key_Z or Qt.Key_0 <= key <= Qt.Key_9:
        return key
    return {
        Qt.Key_Control: 0x11,
        Qt.Key_Alt: 0x12,
        Qt.Key_Shift: 0x10,
        Qt.Key_Meta: 0x5B,
        Qt.Key_Space: 0x20,
        Qt.Key_Return: 0x0D,
        Qt.Key_Enter: 0x0D,
        Qt.Key_Escape: 0x1B,
        Qt.Key_Tab: 0x09,
        Qt.Key_Backtab: 0x09,
        Qt.Key_Backspace: 0x08,
        Qt.Key_Left: 0x25,
        Qt.Key_Up: 0x26,
        Qt.Key_Right: 0x27,
        Qt.Key_Down: 0x28,
        Qt.Key_ScrollLock: 0x91,
        Qt.Key_Print: 0x2C,
        Qt.Key_Pause: 0x13,
    }.get(key)


class HotkeyDialog(QDialog):
    """保留最后一次完整按下的组合，松开部分按键时不改写待确认的结果。"""

    def __init__(self, parent=None, target=False):
        super().__init__(parent)
        self.setWindowTitle("录入目标按键" if target else "录入触发按键")
        self.target = target
        self.held = {}
        self.keys = ()
        prompt = QLabel("按下单键或组合键。鼠标按键请在这里按下。")
        self.preview = QLabel("等待录入…")
        self.preview.setMinimumSize(320, 56)
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.PlainText)
        for label in (prompt, self.preview):
            label.setAlignment(Qt.AlignCenter)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.confirm_btn = QPushButton("确认")
        self.confirm_btn.setEnabled(False)
        self.confirm_btn.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        for button in (self.confirm_btn, cancel):
            button.setFocusPolicy(Qt.NoFocus)
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(prompt)
        layout.addWidget(self.preview)
        layout.addLayout(buttons)

    def record(self, identity, vk):
        self.held[identity] = vk
        keys = ordered_keys(self.held.values())
        error = key_error(keys, self.target)
        self.keys = () if error else keys
        self.preview.setText(error or key_names(keys))
        self.confirm_btn.setEnabled(bool(self.keys))

    def event(self, event):
        # 在 Qt 用 Tab 切换焦点、用回车确认或用 Esc 关闭窗口之前拦截。
        kind = event.type()
        if kind == QEvent.ShortcutOverride:
            event.accept()
            return True
        if kind in (QEvent.KeyPress, QEvent.KeyRelease):
            if not event.isAutoRepeat():
                vk = keyboard_vk(event)
                identity = ("key", event.nativeScanCode() or event.nativeVirtualKey() or vk)
                if kind == QEvent.KeyPress:
                    self.record(identity, vk)
                else:
                    self.held.pop(identity, None)
            event.accept()
            return True
        if kind == QEvent.WindowDeactivate:
            self.held.clear()
        return super().event(event)

    def mousePressEvent(self, event):
        self.record(("mouse", event.button()), MOUSE_VK.get(event.button()))

    def mouseReleaseEvent(self, event):
        self.held.pop(("mouse", event.button()), None)
