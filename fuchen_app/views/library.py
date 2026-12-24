from dataclasses import asdict
from math import ceil

from PyQt5.QtCore import QAbstractTableModel, QDateTime, QModelIndex, Qt
from PyQt5.QtWidgets import (
    QDateTimeEdit,
    QDialog,
    QGridLayout,
    QHeaderView,
    QLineEdit,
    QScrollArea,
    QTableView,
    QWidget,
)

from ..config_store import SPEEDS, STOP_KEYS, Playback
from ..runtime import State
from ..scripts import Script, describe
from .icons import icon
from .widgets import (
    Combo,
    Elided,
    button,
    clear,
    colors,
    column,
    frame,
    glyph,
    label,
    line,
    row,
    spin_box,
)
from .workbench import ScriptRow


def duration(seconds):
    total = ceil(seconds)
    return f"{total // 60:02}:{total % 60:02}"


class StepModel(QAbstractTableModel):
    titles = ("序号", "间隔", "动作", "按键或位置")

    def __init__(self, script, parent):
        super().__init__(parent)
        self.rows = script.records

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def data(self, index, role):
        if role == Qt.DisplayRole and index.isValid():
            event = self.rows[index.row()]
            return (index.row() + 1, f"{event['interval']} ms", *describe(event))[index.column()]

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.titles[section]


class StepsDialog(QDialog):
    def __init__(self, parent, script, confirm=""):
        super().__init__(parent)
        self.setWindowTitle("查看步骤")
        self.resize(735, 515)
        box = column(self, 20, 14)
        box.addWidget(Elided(script.path.name, "section"))
        box.addWidget(
            label(
                f"共 {len(script.records)} 步    ·    {duration(script.seconds)}    ·    {script.resolution}",
                "muted",
            )
        )
        table = QTableView()
        table.setModel(StepModel(script, table))
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setSelectionBehavior(QTableView.SelectRows)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        for i, width in enumerate((72, 110, 128)):
            table.setColumnWidth(i, width)
        box.addWidget(table, 1)
        foot = row(gap=12)
        if confirm:
            foot.addWidget(label("请核对操作，只运行可信脚本。", "muted"))
        foot.addStretch()
        foot.addWidget(button("取消" if confirm else "关闭", height=39, handler=self.reject))
        if confirm:
            ok = button(confirm, role="primary", height=39, handler=self.accept)
            ok.setAutoDefault(False)
            foot.addWidget(ok)
        box.addLayout(foot)


class ScheduleDialog(QDialog):
    """只预约一次，日期和时间使用本机时区。"""

    def __init__(self, parent, path, options):
        super().__init__(parent)
        self.setWindowTitle("定时执行")
        self.setMinimumWidth(470)
        box = column(self, 22, 14)
        box.addWidget(Elided(path.name, "section"))
        output = "ESP32 硬件" if options.hardware else "软件模拟"
        box.addWidget(label(
            f"{output}   ·   {options.count} 次   ·   {options.speed}×   ·   {options.stop} 停止",
            "muted",
        ))
        box.addWidget(line())
        box.addWidget(label("开始回放时间（本机时间，仅一次）", "bold"))
        self.when = QDateTimeEdit()
        self.when.setDisplayFormat("yyyy-MM-dd    HH:mm:ss")
        self.when.setCalendarPopup(True)
        self.when.setMinimumDate(QDateTime.currentDateTime().date())
        self.when.setFixedHeight(44)
        box.addWidget(self.when)
        shortcuts = row(gap=10)
        for minutes, text in ((1, "1 分钟后"), (10, "10 分钟后"), (60, "1 小时后")):
            shortcuts.addWidget(button(text, height=36, handler=lambda _, m=minutes: self.after(m)))
        box.addLayout(shortcuts)
        note = label(
            f"请保持 Fuchen 运行并提前切到目标窗口。启动延时用于提前 {options.delay} 秒倒计时，"
            "到点开始回放。任务冲突或错过时间将跳过。", "caption",
        )
        note.setWordWrap(True)
        box.addWidget(note)
        self.error = label("", "blue")
        box.addWidget(self.error)
        footer = row(gap=10)
        footer.addStretch()
        footer.addWidget(button("取消", handler=self.reject))
        self.confirm = button(" 确认定时", "timer", "primary", handler=self.accept)
        footer.addWidget(self.confirm)
        box.addLayout(footer)
        self.when.dateTimeChanged.connect(self.validate)
        self.after(1)

    def after(self, minutes):
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(minutes * 60))

    def timestamp(self):
        return self.when.dateTime().toSecsSinceEpoch()

    def validate(self):
        valid = self.timestamp() > QDateTime.currentSecsSinceEpoch()
        self.confirm.setEnabled(valid)
        self.error.setVisible(not valid)
        self.error.setText("" if valid else "请选择未来的日期和时间。")
        return valid

    def accept(self):
        if self.validate():
            super().accept()


class LibraryPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window, self.library = window, window.library
        self.current = None
        self.loading = self.alphabetical = False
        self.rows = []
        box = column(self, gap=16)
        toolbar = row(gap=14)
        self.search = QLineEdit()
        self.search.setFixedHeight(44)
        self.search.setPlaceholderText("搜索本地脚本")
        self.search.setClearButtonEnabled(True)
        self.search_action = self.search.addAction(
            icon("search", colors["sub"], 22), QLineEdit.LeadingPosition
        )
        self.search.textChanged.connect(self.filter)
        toolbar.addWidget(self.search, 1)
        load = button(" 导入脚本", "folder", "", 44, window.import_script, 23)
        load.setFixedWidth(149)
        toolbar.addWidget(load)
        self.record = button(" 新建录制", "record", "primary", 44, window.record, 23)
        self.record.setFixedWidth(164)
        toolbar.addWidget(self.record)
        box.addLayout(toolbar)
        panels = row(gap=13)
        box.addLayout(panels, 1)
        left, right = frame(), frame()
        panels.addWidget(left, 40)
        panels.addWidget(right, 60)
        listing = column(left, (12, 17, 10, 10), 13)
        hdr = row(margin=(8, 0, 8, 0), gap=10)
        hdr.addWidget(label("全部脚本", "section"))
        self.count = label("0", "badge", True)
        hdr.addWidget(self.count)
        hdr.addStretch()
        self.sort = button("", "sort", "plain", 37, self._sort, 22, "按名称排序")
        hdr.addWidget(self.sort)
        listing.addLayout(hdr)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self.list_box = column(content, (0, 0, 2, 0), 3)
        self.scroll.setWidget(content)
        listing.addWidget(self.scroll)
        self.empty = label("还没有脚本\n\n可从上方导入或新建录制", "muted", True)
        self.empty.setWordWrap(True)
        r = column(right, (18, 16, 18, 20))
        r.addWidget(self.empty, 1)
        self.details = QWidget()
        r.addWidget(self.details, 1)
        form = column(self.details)
        title = row(gap=6)
        self.title = Elided("", "section")
        title.addWidget(self.title, 1)
        title.addWidget(
            button("", "edit", "plain", 34, lambda: window.rename(self.current), tip="重命名")
        )
        title.addSpacing(15)
        title.addWidget(
            button(" 查看步骤  ›", "list", "link", 34, lambda: window.steps(self.current))
        )
        form.addLayout(title)
        self.filename = Elided("", "caption")
        form.addWidget(self.filename)
        form.addStretch(3)
        info = frame("soft")
        info.setFixedHeight(72)
        stats = row(info, (5, 12, 5, 12))
        self.stats = []
        for caption in ("时长", "操作数", "录制分辨率"):
            if self.stats:
                stats.addWidget(line(True))
            col = column()
            col.addWidget(label(caption, "caption", True))
            metric = label("", "metric", True)
            self.stats.append(metric)
            col.addWidget(metric)
            stats.addLayout(col, 1)
        form.addWidget(info)
        form.addStretch(2)
        output = row(gap=9)
        output.addWidget(label("回放方式", "subheading"))
        output.addStretch()
        self.output = Combo(["软件模拟", "ESP32 硬件"], height=36)
        self.output.setMinimumWidth(163)
        output.addWidget(self.output)
        form.addLayout(output)
        form.addStretch(2)
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        self.times = spin_box(1, 1, 9999)
        self.speed = Combo([f"{s}×" for s in SPEEDS], "1.0×", 36)
        self.delay = spin_box(2, 0, 60, 1, " 秒")
        self.stop = Combo(STOP_KEYS, "Esc", 36)
        for i, (name, control) in enumerate(
            (
                ("执行次数", self.times),
                ("回放速度", self.speed),
                ("启动延时", self.delay),
                ("停止按键", self.stop),
            )
        ):
            col = column(gap=7)
            col.addWidget(label(name))
            col.addWidget(control)
            grid.addLayout(col, i // 2, i % 2)
        form.addLayout(grid)
        form.addStretch(4)
        note = row(gap=9)
        note.addWidget(glyph("info", 19, "sub"))
        self.hint = Elided("", "caption")
        note.addWidget(self.hint, 1)
        self.manage = button(
            "设备管理", role="link", height=30, handler=lambda: window.show_page(2)
        )
        note.addWidget(self.manage)
        form.addLayout(note)
        form.addStretch(3)
        self.play = button(
            " 开始回放", "play", "primary", 50, lambda: window.play(self.current), 23
        )
        self.play.setProperty("large", True)
        launch = row(gap=10)
        self.schedule = button(" 定时执行", "timer", height=50, handler=self.schedule_playback)
        launch.addWidget(self.schedule, 2)
        launch.addWidget(self.play, 3)
        form.addLayout(launch)
        self.output.currentIndexChanged.connect(self._store_options)
        self.times.valueChanged.connect(self._store_options)
        self.delay.valueChanged.connect(self._store_options)
        self.speed.currentIndexChanged.connect(self._store_options)
        self.stop.currentIndexChanged.connect(self._store_options)

    def schedule_playback(self):
        path = self.current
        if not path or self.window.scheduled:
            return
        dialog = ScheduleDialog(self, path, self.library.options(path))
        if dialog.exec_() == QDialog.Accepted:
            self.window.play(path, at=dialog.timestamp())
        dialog.deleteLater()

    def _sort(self):
        self.alphabetical = not self.alphabetical
        self.sort.setToolTip("按最近使用排序" if self.alphabetical else "按名称排序")
        self.filter()

    def filter(self):
        query = self.search.text().strip().casefold()
        entries = [(p, t) for p, t in self.library.entries if query in p.name.casefold()]
        if self.alphabetical:
            entries.sort(key=lambda item: item[0].name.casefold())
        self.count.setText(str(len(entries)))
        if self.current not in {path for path, _ in entries}:
            self.current = entries[0][0] if entries else None
        self.rows = []
        clear(self.list_box)
        for path, stamp in entries:
            if self.rows:
                self.list_box.addWidget(line())
            item = ScriptRow(self.window, path, stamp, selected=path == self.current)
            item.setFixedHeight(69)
            self.list_box.addWidget(item)
            self.rows.append(item)
        self.list_box.addStretch()
        self._update_details()

    def _update_details(self):
        self.details.setVisible(bool(self.current))
        self.empty.setVisible(not self.current)
        if not self.current:
            self.empty.setText(
                "没有匹配的脚本" if self.search.text() else "还没有脚本\n\n可从上方导入或新建录制"
            )
            return
        try:
            script = Script.read(self.current)
        except (ValueError, OSError) as exc:
            self.empty.setText(str(exc))
            self.empty.show()
            self.details.hide()
            self.current = None
            return
        self.title.set_full(script.path.stem)
        self.filename.set_full(script.path.name)
        for w, value in zip(
            self.stats, (duration(script.seconds), len(script.records), script.resolution)
        ):
            w.setText(str(value))
        opts = self.library.options(self.current)
        self.loading = True
        self.times.setValue(opts.count)
        self.speed.setCurrentIndex(SPEEDS.index(opts.speed))
        self.delay.setValue(opts.delay)
        self.stop.setCurrentText(opts.stop)
        self.output.setCurrentIndex(int(opts.hardware))
        self.loading = False
        self.sync()

    def _hint(self):
        hw = self.output.currentIndex() == 1
        board = self.window.runtime.board
        self.manage.setVisible(hw)
        self.play.setText(" 开始硬件回放" if hw else " 开始回放")
        stop = f"按 {self.stop.currentText()} 停止"
        if hw:
            self.hint.set_full(
                f"{board.name}  ·  绝对坐标  ·  {stop}" if board.modern else "请连接 Fuchen HID 3"
            )
        else:
            self.hint.set_full("回放时" + stop)

    def _store_options(self):
        if self.current and not self.loading:
            options = Playback(
                self.times.value(),
                SPEEDS[self.speed.currentIndex()],
                self.delay.value(),
                self.stop.currentText(),
                self.output.currentIndex() == 1,
            )
            self.library.prefs.options[self.current.name] = asdict(options)
            self._hint()
            self.window.persist()
            self.window.home.refresh()

    def sync(self):
        enabled = self.window.runtime.state == State.IDLE
        self.record.setEnabled(enabled)
        for field in (self.times, self.speed, self.delay, self.stop, self.output):
            field.setEnabled(enabled)
        self._hint()
        self.play.setEnabled(enabled)
        plan = self.window.scheduled
        self.schedule.setEnabled(enabled and not plan)
        self.schedule.setText(" 已预约" if plan and plan.script.path == self.current else " 定时执行")
        self.schedule.setToolTip(
            f"当前预约为 {plan.script.path.name}，可在窗口顶部取消。" if plan else "按本机时间预约一次回放"
        )
