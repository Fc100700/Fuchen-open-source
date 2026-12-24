from PyQt5.QtWidgets import QFileDialog, QMessageBox, QWidget

from .. import VERSION
from ..config_store import FUNCTION_KEYS, local_path
from ..runtime import State
from .information import InformationDialog
from .widgets import (
    Combo,
    Elided,
    button,
    column,
    frame,
    glyph,
    label,
    line,
    row,
    spin_box,
)


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window, self.prefs = window, window.store.prefs
        box = column(self, gap=12)
        paths = frame()
        location = row(paths, (20, 12, 20, 12), 10)
        location.addWidget(glyph("folder", 23))
        location.addWidget(label("脚本保存位置", "subheading"))
        self.path = Elided(str(window.store.folder), "muted")
        location.addWidget(self.path, 1)
        self.choose = button("更改目录", height=37, handler=self.change_folder)
        location.addWidget(self.choose)
        box.addWidget(paths)
        panels = row(gap=14)
        box.addLayout(panels, 1)
        left, right = frame(), frame()
        panels.addWidget(left, 1)
        panels.addWidget(right, 1)
        task, appearance = column(left, 21, 8), column(right, 21, 8)
        for panel, name, symbol in (
            (task, "快捷键与录制", "keyboard"),
            (appearance, "外观与行为", "settings"),
        ):
            header = row(gap=9)
            header.addWidget(glyph(symbol, 25))
            header.addWidget(label(name, "section"))
            header.addStretch()
            panel.addLayout(header)
            panel.addStretch()

        def field(panel, name, control):
            pair = row(gap=7)
            pair.addWidget(label(name))
            pair.addStretch()
            control.setFixedWidth(177)
            pair.addWidget(control)
            panel.addLayout(pair)
            panel.addStretch()
            return control

        self.hotkeys = {}
        for name, attr in (
            ("连点启停", "click_key"),
            ("开始录制", "record_key"),
            ("回放所选脚本", "play_key"),
        ):
            keys = FUNCTION_KEYS if attr == "click_key" else ("未设置", *FUNCTION_KEYS)
            combo = field(task, name, Combo(keys, getattr(self.prefs, attr) or "未设置"))
            combo.activated[str].connect(lambda value, k=attr: self.change_key(k, value))
            self.hotkeys[attr] = combo
        self.delay = field(task, "录制倒计时", spin_box(self.prefs.countdown, 0, 60, suffix=" 秒"))
        self.delay.valueChanged.connect(self.countdown)
        self.default_output = field(
            task,
            "默认回放方式",
            Combo(
                ["软件模拟", "ESP32 硬件"],
                "ESP32 硬件" if self.prefs.default_hardware else "软件模拟",
            ),
        )
        self.default_output.setToolTip("用于尚未单独设置回放参数的脚本。")
        self.default_output.activated.connect(
            lambda index: self.update_option("default_hardware", index)
        )
        task.addWidget(line())
        task.addWidget(label("Esc 停止录制并保存。回放停止键在脚本库设置。", "tiny"))
        for title, key, items in (
            ("界面主题", "dark", ("浅色", "深色")),
            ("系统提示音", "sound", ("关闭", "开启")),
            ("关闭主窗口", "tray", ("退出程序", "最小化到托盘")),
        ):
            combo = field(appearance, title, Combo(items, items[int(getattr(self.prefs, key))]))
            combo.activated.connect(lambda index, k=key: self.update_option(k, index))
        self.reset = field(
            appearance, "本地数据", button("清除使用记录", height=40, handler=self.reset_history)
        )
        appearance.addWidget(line())
        appearance.addWidget(label("清除使用记录后，脚本文件和协议确认仍保留。", "tiny"))

        about = frame()
        footer = row(about, (20, 11, 20, 11), 12)
        footer.addWidget(glyph("logo", 28))
        footer.addWidget(label("当前版本", "muted"))
        footer.addWidget(label(VERSION, "version"))
        self.check_update = button("检查更新", height=36, tip="此版本暂未开放更新检查")
        self.check_update.setEnabled(False)
        footer.addWidget(self.check_update)
        footer.addStretch()
        for index, title in enumerate(("使用帮助", "软件声明", "使用协议")):
            if index:
                divider = line(vertical=True)
                divider.setFixedHeight(16)
                footer.addWidget(divider)
            footer.addWidget(
                button(title, role="link", height=36, handler=lambda _, t=title: self.show_info(t))
            )
        box.addWidget(about)

    def show_info(self, title):
        dialog = InformationDialog(title, self.window)
        dialog.exec_()
        dialog.deleteLater()

    def change_key(self, key, value):
        value = "" if value == "未设置" else value
        if value and any(
            value == getattr(self.prefs, other) for other in self.hotkeys if other != key
        ):
            self.window.notice("快捷键已用于其他操作，请重新选择。")
        else:
            setattr(self.prefs, key, value)
            self.window.persist()
            self.window.runtime.bind_idle()
        self.window.sync()

    def countdown(self):
        self.prefs.countdown = self.delay.value()
        self.window.persist()
        self.window.home.refresh()

    def update_option(self, key, index):
        setattr(self.prefs, key, bool(index))
        self.window.persist()
        if key == "default_hardware":
            self.window.refresh()
        if key == "dark":
            self.window.theme()

    def change_folder(self):
        value = QFileDialog.getExistingDirectory(
            self, "选择脚本目录", str(self.window.store.folder)
        )
        if not value:
            return
        try:
            path = local_path(value)
            if path == self.window.store.folder:
                return
            if not path.is_dir():
                raise ValueError("请选择有效的本地目录。")
        except (ValueError, OSError) as exc:
            self.window.notice(str(exc))
            return
        self.prefs.folder = str(path)
        self.prefs.clear_history()
        self.path.set_full(str(path))
        self.window.refresh()
        if self.window.persist():
            self.window.notice("已切换脚本目录，原脚本保留在原位置。")

    def reset_history(self):
        if (
            QMessageBox.question(
                self,
                "清除使用记录",
                "清除最近使用时间、回放参数和脚本确认记录？脚本文件将保留。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.prefs.clear_history()
            self.window.refresh()
            if self.window.persist():
                self.window.notice("已清除使用记录，脚本按修改时间排列。")

    def sync(self):
        idle = self.window.runtime.state == State.IDLE
        for attr, combo in self.hotkeys.items():
            combo.setEnabled(idle)
            combo.setCurrentText(getattr(self.prefs, attr) or "未设置")
        self.default_output.setEnabled(idle)
        self.choose.setEnabled(idle)
        self.reset.setEnabled(idle)
