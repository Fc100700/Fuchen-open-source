"""设备管理。枚举不连接设备，只有用户确认后才允许写 Flash。"""

from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, QTimer
from PyQt5.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from ..config_store import local_path
from ..ports import choose_port, scan_ports
from ..runtime import State
from ..script_workers import test_mapping
from .widgets import Combo, Elided, button, column, frame, glyph, label, line, row


class ConnectionJob(QThread):
    def __init__(self, board, action, port):
        super().__init__()
        self.board, self.action, self.port = board, action, port
        self.success, self.message = False, "连接已中断"

    def run(self):
        try:
            board = self.board
            if self.action == "连接":
                if self.port not in scan_ports():
                    raise RuntimeError("串口已变化，请刷新后重新选择。")
                board.connect(self.port.name)
                self.message = "已连接 " + board.description
            elif self.action == "断开":
                board.close()
                self.message = "已断开连接，串口已释放。"
            elif self.action == "测试定位":
                self.message = test_mapping(board)
            elif self.action == "释放按键":
                board.release()
                self.message = "已请求设备释放所有按键。"
            else:
                board.ping()
                self.message = "通信正常，设备已应答。"
            self.success = True
        except Exception as exc:
            self.message = str(exc) or type(exc).__name__


def port_combo():
    combo = Combo([], height=40)
    combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    combo.currentIndexChanged.connect(lambda: combo.setToolTip(combo.currentText()))
    return combo


def heading(panel, name, symbol):
    title = row(gap=9)
    title.addWidget(glyph(symbol, 25))
    title.addWidget(label(name, "section"))
    title.addStretch()
    panel.addLayout(title)
    return title


def note(text):
    w = label(text, "caption")
    w.setWordWrap(True)
    return w


class DevicePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.runtime = window.runtime
        self.board = self.runtime.board
        self.worker = None
        self.ports = None
        self.action = ""
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(600)
        self.log.setObjectName("deviceLog")
        self.log.setPlaceholderText("连接和烧录记录会显示在这里")
        self.log.setMinimumHeight(60)
        self.stack = QStackedWidget()
        layout = column(self, gap=14)
        nav = row()
        self.tabs = QButtonGroup(self)
        for i, name in enumerate(("设备连接", "固件烧录")):
            tab = button(name, role=("left", "right")[i], height=41)
            tab.setFixedWidth(136)
            tab.setCheckable(True)
            tab.setChecked(i == 0)
            self.tabs.addButton(tab, i)
            nav.addWidget(tab)
        nav.addStretch()
        nav.addWidget(label("ESP32-S3   /   USB HID", "caption"))
        self.tabs.idClicked.connect(self.stack.setCurrentIndex)
        layout.addLayout(nav)
        layout.addWidget(self.stack, 1)
        self._connection()
        self._flash()
        self.stack.currentChanged.connect(self._tab)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1600)

    def _connection(self):
        page = QWidget()
        self.stack.addWidget(page)
        body = row(page, gap=14)
        left, right = frame(), frame()
        body.addWidget(left, 52)
        body.addWidget(right, 48)
        config = column(left, 21, 9)
        heading(config, "串口连接", "device")
        config.addStretch()
        config.addWidget(label("运行串口"))
        ports = row(gap=8)
        self.serial = port_combo()
        self.refresh_btn = button("刷新", height=40, handler=lambda: self.refresh(True))
        ports.addWidget(self.serial, 1)
        ports.addWidget(self.refresh_btn)
        config.addLayout(ports)
        self.summary = Elided("等待选择设备", "blue")
        config.addWidget(self.summary)
        config.addStretch()
        config.addWidget(line())
        config.addStretch()
        self.link_hint = note("连接开发板原生 USB 口，选择运行串口。首次使用请先烧录固件。")
        config.addWidget(self.link_hint)
        tests = row(gap=7)
        self.tests = []
        for name in ("测试连接", "测试定位", "释放按键"):
            w = button(name, height=37, handler=lambda _, n=name: self.start_link(n))
            tests.addWidget(w, 1)
            self.tests.append(w)
        self.tests[1].setToolTip("只移动指针，不点击。验证绝对坐标的屏幕范围。")
        config.addLayout(tests)
        config.addStretch()
        self.connect_btn = button("连接设备", "power", "primary", 46, self.toggle_link)
        config.addWidget(self.connect_btn)
        panel = column(right, 20, 10)
        heading(panel, "设备信息", "info")
        self.values = []
        for title in ("固件", "输出能力", "通信速率"):
            pair = row(gap=8)
            pair.addWidget(label(title, "caption"))
            value = Elided("—", "bold")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.values.append(value)
            pair.addWidget(value, 1)
            panel.addLayout(pair)
        panel.addWidget(line())
        self.log_slot = column(gap=6)
        panel.addLayout(self.log_slot, 1)
        self.log_slot.addWidget(label("操作日志", "bold"))
        self.log_slot.addWidget(self.log, 1)

    def _flash(self):
        page = QWidget()
        self.stack.addWidget(page)
        body = row(page, gap=14)
        left, right = frame(), frame()
        body.addWidget(left, 53)
        body.addWidget(right, 47)
        config = column(left, 20, 8)
        heading(config, "Fuchen HID 3", "device")
        config.addWidget(label("ESP32-S3 N16R8   ·   16 MB Flash", "caption"))
        config.addStretch(1)
        config.addWidget(note("按住 BOOT，点按 EN 或 RESET，再松开 BOOT。请选择新出现的下载串口。"))
        ports = row(gap=8)
        self.download = port_combo()
        self.rescan = button("刷新", height=40, handler=lambda: self.refresh(True))
        ports.addWidget(self.download, 1)
        ports.addWidget(self.rescan)
        config.addLayout(ports)
        baud = row(gap=8)
        baud.addWidget(label("烧录波特率"))
        baud.addStretch()
        self.baud = Combo(["921600", "460800", "115200"], height=36)
        baud.addWidget(self.baud)
        config.addLayout(baud)
        self.backup = QCheckBox("写入前备份并校验原固件")
        config.addWidget(self.backup)
        config.addStretch(1)
        config.addWidget(line())
        self.flash_hint = note("请先选择下载串口。")
        config.addWidget(self.flash_hint)
        actions = row(gap=9)
        self.detect = button("检测设备", height=43, handler=lambda: self.start_flash(False))
        self.burn = button(
            "开始烧录", role="primary", height=43, handler=lambda: self.start_flash(True)
        )
        actions.addWidget(self.detect, 2)
        actions.addWidget(self.burn, 3)
        config.addLayout(actions)
        panel = column(right, 20, 11)
        heading(panel, "烧录进度", "list")
        self.progress = QProgressBar()
        self.progress.setFixedHeight(13)
        self.progress.setTextVisible(False)
        self.status = note("等待操作")
        self.status.setMinimumHeight(36)
        panel.addWidget(self.progress)
        panel.addWidget(self.status)
        panel.addWidget(line())
        panel.addWidget(label("镜像清单", "bold"))
        panel.addWidget(note("引导程序  ·  分区表  ·  OTA 启动信息\nFuchen HID 3  /  应用程序"))
        panel.addWidget(line())
        self.flash_log = column(gap=6)
        self.flash_log.addWidget(label("操作日志", "bold"))
        panel.addLayout(self.flash_log, 1)
        self.download.currentIndexChanged.connect(self.sync)

    def _tab(self, index):
        (self.flash_log if index else self.log_slot).addWidget(self.log, 1)
        self.log.show()
        self.refresh(True)

    def append(self, text):
        self.log.appendPlainText(datetime.now().strftime("%H:%M:%S  ") + text)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh(True)

    def poll(self):
        if self.runtime.state != State.IDLE:
            return
        if self.board.name:
            try:
                # Windows ClearCommError checks a stale handle without sending bytes.
                _ = self.board.port.in_waiting
            except OSError:
                self.board._drop()
                self.append("设备已掉线。")
                self.window.sync()
                self.window.notice("ESP32 连接已中断。")
        if self.isVisible():
            self.refresh()

    def refresh(self, force=False):
        if self.worker:
            return
        try:
            ports = scan_ports()
        except (ImportError, OSError) as exc:
            if force:
                self.append(f"串口枚举失败。{exc}")
            ports = []
        if ports == self.ports and not force:
            return
        self.ports = ports
        runtime = [p for p in ports if not p.native]
        old = self.serial.currentData()
        name = self.board.name or (old.name if old else self.window.store.prefs.last_port)
        choice = next((p for p in runtime if p.name == name), None)
        if choice is None:
            preferred = [p for p in runtime if p.runtime]
            choice = (
                preferred[0] if len(preferred) == 1 else runtime[0] if len(runtime) == 1 else None
            )
        download = [p for p in ports if not p.runtime]
        for combo, items, selected, empty in (
            (self.serial, runtime, choice, "未发现运行串口"),
            (
                self.download,
                download,
                choose_port(download, self.download.currentData()),
                "未发现下载串口",
            ),
        ):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("请选择串口" if items else empty, None)
            for port in items:
                combo.addItem(port.label, port)
            combo.setCurrentIndex(items.index(selected) + 1 if selected in items else 0)
            combo.blockSignals(False)
            combo.setToolTip(combo.currentText())
        self.sync()

    def toggle_link(self):
        self.start_link("断开" if self.board.name else "连接")

    def start_link(self, action):
        port = self.serial.currentData()
        if action == "连接" and not port:
            self.window.notice("请选择运行串口。")
            return
        self.action = action
        if not self.runtime.begin_device():
            return
        self.worker = ConnectionJob(self.board, action, port)
        self.worker.finished.connect(self.finished)
        self.append("正在" + action + "…")
        self.worker.start()

    def start_flash(self, write):
        if self.runtime.state != State.IDLE:
            return
        port = self.download.currentData()
        if not port or port.runtime:
            self.window.notice("请选择下载模式串口。")
            return
        try:
            from ..flasher import CheckError, Job, load_images
        except ImportError as exc:
            self.window.notice(f"烧录依赖缺失，请安装项目依赖。{exc}")
            return
        backup = None
        if write:
            try:
                load_images()
            except CheckError as exc:
                self.window.notice(str(exc))
                return
            if self.backup.isChecked():
                folder = QFileDialog.getExistingDirectory(self, "选择原固件备份目录")
                if not folder:
                    return
                try:
                    backup = local_path(
                        Path(folder) / datetime.now().strftime("S3_%Y%m%d_%H%M%S.bin")
                    )
                except (OSError, ValueError) as exc:
                    self.window.notice(str(exc))
                    return
            message = (
                f"将 Fuchen HID 3 写入 {port.label}。\n"
                "将覆盖引导程序、分区表、OTA 信息和应用，原数据可能无法访问。\n"
                + (f"备份到 {backup}" if backup else "未勾选备份，原固件可能丢失。")
                + "\n请核对目标板，写入和校验完成前不要断电。确定烧录？"
            )
            if (
                QMessageBox.warning(
                    self, "确认覆盖固件", message, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                )
                != QMessageBox.Yes
            ):
                return
        self.action = "烧录" if write else "检测"
        if not self.runtime.begin_device():
            return
        self.show_progress(0, "正在" + self.action)
        self.worker = Job(port, int(self.baud.currentText()), write, backup, self.board)
        self.worker.info.connect(self.append)
        self.worker.progress.connect(self.show_progress)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def show_progress(self, pct, text):
        self.progress.setValue(pct)
        self.status.setText(f"{pct}%   {text}")

    def finished(self):
        job, self.worker = self.worker, None
        self.append(job.message)
        if self.action in ("烧录", "检测"):
            if job.success:
                self.show_progress(100, "烧录校验通过" if self.action == "烧录" else "检测通过")
            else:
                self.status.setText(job.message)
        elif self.action == "连接" and job.success:
            self.window.store.prefs.last_port = self.board.name
            self.window.persist()
        job.deleteLater()
        self.runtime.end_device()
        self.refresh(True)
        self.window.notice(job.message)

    def sync(self):
        idle = self.runtime.state == State.IDLE
        board = self.board
        linked = bool(board.name)
        self.summary.set_full("设备已连接" if linked else "等待连接设备")
        self.serial.setEnabled(idle and not linked)
        self.refresh_btn.setEnabled(idle)
        self.connect_btn.setText(" 断开连接" if linked else " 连接设备")
        self.connect_btn.setEnabled(idle and (linked or bool(self.serial.currentData())))
        for i, w in enumerate(self.tests):
            w.setEnabled(idle and linked and (i != 1 or board.modern))
        self.link_hint.setText(
            "测试定位会移动光标两次，不会点击。多屏回放前请先测试。"
            if board.modern
            else "旧版固件可用于连发。绝对坐标回放需要升级至 Fuchen HID 3。"
            if linked
            else "连接开发板原生 USB 口，选择运行串口。首次使用请先烧录固件。"
        )
        desc = (
            "键盘 · 五键鼠标 · 绝对坐标"
            if board.modern
            else "基础键鼠"
            if board.keyboard
            else "仅鼠标"
        )
        for label_, value in zip(
            self.values,
            (
                ("Fuchen HID 3" if board.modern else board.version.removeprefix("PONG ")),
                desc,
                "921600 bps",
            ),
        ):
            label_.set_full(value if linked else "—")
        for w in (self.download, self.rescan, self.baud, self.backup):
            w.setEnabled(idle)
        ready = bool(self.download.currentData())
        self.flash_hint.setText(
            "操作前将释放串口，写入会覆盖原固件。" if ready else "正在等待下载串口，可手动刷新。"
        )
        self.detect.setEnabled(idle and ready)
        self.burn.setEnabled(idle and ready)
        for tab in self.tabs.buttons():
            tab.setEnabled(self.runtime.state != State.DEVICE)
