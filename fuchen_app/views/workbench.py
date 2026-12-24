from datetime import datetime

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QButtonGroup, QDialog, QFrame, QMenu, QSizePolicy, QWidget

from ..config_store import FUNCTION_KEYS
from ..hid_keys import key_names
from ..runtime import State
from .hero import Hero
from .key_picker import HotkeyDialog
from .widgets import (
    Combo,
    Elided,
    button,
    clear,
    column,
    frame,
    glyph,
    label,
    line,
    row,
    spin_box,
)


def friendly_date(stamp):
    value = datetime.fromtimestamp(stamp)
    days = (datetime.now().date() - value.date()).days
    if days in (0, 1):
        return ("今天 " if days == 0 else "昨天 ") + value.strftime("%H:%M")
    if value.year != datetime.now().year:
        return value.strftime("%Y-%m-%d")
    return f"{value.month} 月 {value.day} 日"


class ScriptRow(QFrame):
    def __init__(self, window, path, stamp, *, recent=False, selected=False):
        super().__init__()
        self.window, self.path = window, path
        self.setObjectName("selectedRow" if selected else "row")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(56)
        self.setToolTip(path.name)
        box = row(self, (9, 2, 6, 2), 12)
        tile = glyph("file", 27)
        tile.setObjectName("tile")
        tile.setFixedSize(45, 45)
        box.addWidget(tile)
        texts = column(gap=2)
        texts.addStretch()
        texts.addWidget(Elided(path.stem, "selected" if selected else "bold"))
        texts.addWidget(Elided(friendly_date(stamp), "caption"))
        texts.addStretch()
        box.addLayout(texts, 1)
        if recent:
            if window.library.options(path).hardware:
                badge = label("ESP32", "badge", True)
                badge.setFixedHeight(29)
                box.addWidget(badge)
            self.play = button("", "play", "tool", 36, lambda: window.play(path), 20, "回放脚本")
            self.play.setFixedWidth(40)
            self.play.setEnabled(window.runtime.state == State.IDLE)
            box.addWidget(self.play)
        box.addWidget(button("", "more", "plain", 33, self.menu, 22, "更多操作"))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.window.select_script(self.path)
        elif event.button() == Qt.RightButton:
            self.menu()

    def menu(self):
        menu = QMenu(self)
        menu.addAction("查看步骤", lambda: self.window.steps(self.path))
        menu.addAction("重命名", lambda: self.window.rename(self.path))
        menu.addAction("复制脚本", lambda: self.window.duplicate(self.path))
        menu.addAction("打开文件夹", self.window.open_folder)
        menu.exec_(self.mapToGlobal(self.rect().topRight()))
        menu.deleteLater()


class Workbench(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.prefs = window.store.prefs
        box = row(self, gap=13)
        left = column(gap=14)
        self.hero = Hero(window)
        left.addWidget(self.hero, 45)
        self.lower = frame()
        self.recent_box = column(self.lower, (21, 17, 20, 14), 7)
        left.addWidget(self.lower, 52)
        box.addLayout(left, 59)
        right = frame()
        box.addWidget(right, 41)
        controls = column(right, (20, 18, 20, 19), 6)
        title = row(gap=9)
        title.addWidget(glyph("mouse", 27))
        title.addWidget(label("连点器", "section"))
        title.addStretch()
        self.status = label("", "caption")
        title.addWidget(self.status)
        controls.addLayout(title)
        controls.addStretch()

        def field(text, *widgets):
            field_row = row(gap=10)
            field_row.addWidget(label(text))
            field_row.addSpacing(5)
            for w in widgets:
                field_row.addWidget(w, 1)
            controls.addLayout(field_row)
            controls.addStretch()

        self.output = Combo(["软件模拟", "ESP32 硬件"], height=37)
        self.output.setCurrentIndex(int(self.prefs.click_hardware))
        self.mode = Combo(["按键切换", "按住连发"], height=37)
        self.mode.setCurrentIndex(int(self.prefs.hold))
        field("执行方式", self.output)
        field("触发方式", self.mode)
        self.hotkey = Combo(FUNCTION_KEYS, self.prefs.click_key, 37, keyboard=True)
        self.hotkey.activated[str].connect(window.set_click_key)
        self.trigger = button(" 录入", "keyboard", height=37, handler=lambda: self.capture(False))
        self.trigger.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        field("触发按键", self.hotkey, self.trigger)
        self.capture_target = button(" 录入", "keyboard", "link", 32, lambda: self.capture(True))
        self.capture_target.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        target = row(gap=7)
        target.addWidget(label("目标按键"))
        target.addWidget(self.capture_target, 1)
        controls.addLayout(target)
        segments = row()
        self.group = QButtonGroup(self)
        for i, (title, role) in enumerate(
            zip(("左键", "中键", "右键"), ("left", "middle", "right"))
        ):
            b = button(title, role=role, height=39)
            b.setCheckable(True)
            self.group.addButton(b, i)
            b.setChecked(not self.prefs.target and i == self.prefs.click_button)
            segments.addWidget(b, 1)
        self.group.idClicked.connect(self.select_mouse)
        controls.addLayout(segments)
        controls.addStretch()
        self.interval = spin_box(self.prefs.interval, 0.01, 3600, 0.001, " 秒")
        self.interval.setDecimals(3)
        self.interval.setValue(self.prefs.interval)
        self.interval.setToolTip("0.010 秒 = 10 毫秒。组合键和串口传输可能限制实际速度。")
        field("连发间隔", self.interval)
        controls.addWidget(line())
        controls.addStretch()
        self.hint = Elided("", "caption")
        controls.addWidget(self.hint)
        self.toggle = button(" 启用连点器", "power", "primary", 47, self._toggle, 23)
        self.toggle.setProperty("large", True)
        self.toggle.setFocusPolicy(Qt.NoFocus)
        action = row(gap=8)
        self.speed_test = button(
            " 点击测速", "timer", height=47, handler=window.open_click_test, tip="打开点击速度测试"
        )
        action.addWidget(self.speed_test)
        self.pad = label("连发测试区", "tile", True)
        self.pad.setToolTip("可把指针停在这里，避免误点停用按钮。")
        self.pad.setFixedHeight(47)
        action.addWidget(self.pad, 3)
        action.addWidget(self.toggle, 2)
        controls.addLayout(action)
        self.recent_rows = []
        self.output.currentIndexChanged.connect(self._change)
        self.mode.currentIndexChanged.connect(self._change)
        self.interval.valueChanged.connect(self._change)
        window.runtime.counts.connect(self.show_counts)

    def show_counts(self, starts, confirmed, detected):
        if self.window.runtime.state in (State.ARMED, State.CLICKING):
            self.hint.set_full(
                f"触发 {starts} 次   ·   连发 {confirmed} 次   ·   检测 {detected} 次"
            )
            self.hint.setToolTip(
                self.hint.full + "\n检测为 Windows 按键状态采样，不代表应用收到输入。"
            )

    def select_mouse(self, index):
        self.prefs.target = []
        self.prefs.click_button = index
        self._change()

    def capture(self, target):
        dlg = HotkeyDialog(self, target)
        if dlg.exec_() == QDialog.Accepted:
            if target:
                self.prefs.target = list(dlg.keys)
                self.group.setExclusive(False)
                for b in self.group.buttons():
                    b.setChecked(False)
                self.group.setExclusive(True)
            else:
                self.prefs.trigger = list(dlg.keys)
            self._change()
        dlg.deleteLater()

    def _change(self):
        self.prefs.click_hardware = self.output.currentIndex() == 1
        self.prefs.hold = self.mode.currentIndex() == 1
        self.prefs.interval = self.interval.value()
        self.window.persist()
        self.sync()

    def _toggle(self):
        rt = self.window.runtime
        if rt.state == State.IDLE:
            if self.prefs.click_hardware and not rt.board.name:
                self.window.notice(
                    "请先连接 ESP32。", [("设备管理", lambda: self.window.show_page(2))]
                )
                return
            rt.enable()
        else:
            rt.disable()

    @staticmethod
    def show_combo(widget, text):
        widget.setText(
            " " + widget.fontMetrics().elidedText(text, Qt.ElideRight, max(92, widget.width() - 52))
        )
        widget.setToolTip(text + "  ·  点击重新录入")

    def refresh_keys(self):
        self.show_combo(self.trigger, key_names(self.prefs.trigger))
        self.show_combo(
            self.capture_target, key_names(self.prefs.target) if self.prefs.target else "录入按键"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh_keys()

    def sync(self):
        rt = self.window.runtime
        state = rt.state
        idle = state == State.IDLE
        armed = state in (State.ARMED, State.CLICKING)
        key = self.prefs.click_key
        self.hotkey.setCurrentText(key)
        self.hotkey.setVisible(not self.prefs.hold)
        self.trigger.setVisible(self.prefs.hold)
        self.refresh_keys()
        self.status.setText("●  " + ("等待触发" if state == State.ARMED else state.value))
        self.status.setObjectName("blue" if armed else "caption")
        self.status.style().polish(self.status)
        if self.prefs.click_hardware and not rt.board.name:
            hint = "请先在设备管理中连接 ESP32"
        elif self.prefs.hold:
            hint = "按住触发键连发，松开即停" if armed else "触发键也会传给当前窗口"
        elif state == State.CLICKING:
            hint = f"按 {key} 暂停连点"
        else:
            hint = f"按 {key} 开始连点" if armed else f"启用后按 {key} 开始或暂停"
        self.hint.set_full(hint)
        self.speed_test.setVisible(not armed)
        self.pad.setVisible(armed)
        self.toggle.setText(" 停用" if armed else " 启用连点器")
        self.toggle.setEnabled(idle or armed)
        for widget in (
            self.output,
            self.mode,
            self.trigger,
            self.capture_target,
            self.hotkey,
            self.interval,
            self.hero.record,
            *self.group.buttons(),
        ):
            widget.setEnabled(idle)
        for item in self.recent_rows:
            item.play.setEnabled(idle)

    def refresh(self):
        clear(self.recent_box)
        self.recent_rows = []
        entries = self.window.library.entries[:3]
        heading = row(margin=(2, 0, 0, 0))
        heading.addWidget(label("最近脚本" if entries else "第一次录制", "section"))
        heading.addStretch()
        self.recent_box.addLayout(heading)
        if entries:
            heading.addWidget(
                button(
                    "查看全部  ›", role="link", height=33, handler=lambda: self.window.show_page(1)
                )
            )
            for path, stamp in entries:
                if self.recent_rows:
                    self.recent_box.addWidget(line())
                item = ScriptRow(self.window, path, stamp, recent=True)
                self.recent_rows.append(item)
                self.recent_box.addWidget(item, 1)
            if len(entries) < 3:
                self.recent_box.addStretch(3 - len(entries))
            return
        heading.addWidget(
            button(
                "隐藏指引" if self.prefs.guide else "显示指引",
                role="quiet",
                height=33,
                handler=self._guide,
            )
        )
        self.recent_box.addStretch()
        if self.prefs.guide:
            delay = self.prefs.countdown
            for i, text in enumerate(
                (
                    "点击「开始录制」",
                    f"在 {delay} 秒倒计时内切换到目标窗口" if delay else "开始后切换到目标窗口",
                    "完成操作后，按  Esc  停止并保存",
                ),
                1,
            ):
                step = row(margin=(10, 0, 0, 0), gap=22)
                num = label(i, "number", True)
                num.setFixedSize(32, 32)
                step.addWidget(num)
                step.addWidget(label(text))
                step.addStretch()
                self.recent_box.addLayout(step)
                self.recent_box.addStretch()
        self.recent_box.addWidget(line())
        foot = row(margin=(8, 9, 0, 9), gap=10)
        foot.addWidget(glyph("folder", 23))
        foot.addWidget(label("保存的脚本会显示在这里", "caption"))
        foot.addStretch()
        self.recent_box.addLayout(foot)

    def _guide(self):
        self.prefs.guide = not self.prefs.guide
        self.window.persist()
        self.refresh()
