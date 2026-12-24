"""多窗口点击同步器。窗口身份只保留在当前会话中。"""

import os

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHeaderView, QLineEdit, QPushButton,
    QScrollArea, QTableWidget, QTableWidgetItem, QWidget,
)

from ..config_store import FUNCTION_KEYS
from ..runtime import State
from ..window_sync import SyncWorker, WINDOW_ERRORS, window_list, window_under_cursor
from .widgets import (
    Combo, Elided, button, clear, column, decorate, frame, glyph, label, line, row,
)


class WindowDialog(QDialog):
    """单选主窗口或从筛选结果中勾选一批跟随窗口。"""

    def __init__(self, parent, source=None, excluded=()):
        super().__init__(parent)
        self.source = source
        self.excluded = set(excluded)
        self.windows = []
        self.setWindowTitle("添加跟随窗口" if source else "选择主窗口")
        self.resize(780, 490)
        box = column(self, 20, 14)
        filters = row(gap=10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索窗口标题、程序名或句柄")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(40)
        filters.addWidget(self.search, 1)
        self.same = QCheckBox("仅同程序")
        self.same.setVisible(bool(source and source.program))
        self.same.setChecked(bool(source and source.program))
        filters.addWidget(self.same)
        filters.addWidget(button("刷新", height=40, handler=self.refresh))
        box.addLayout(filters)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["窗口标题", "程序", "客户区", "句柄"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(39)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((154, 134, 114), 1):
            self.table.setColumnWidth(i, width)
        box.addWidget(self.table, 1)
        footer = row(gap=12)
        if source:
            footer.addWidget(button("全选当前列表", role="link", handler=self.select_all))
            self.table.itemChanged.connect(self.update_choice)
            self.table.cellClicked.connect(self.toggle)
        else:
            self.table.cellDoubleClicked.connect(lambda *_: self.accept())
            self.table.itemSelectionChanged.connect(self.update_choice)
        self.summary = label("", "caption")
        footer.addWidget(self.summary)
        footer.addStretch()
        footer.addWidget(button("取消", handler=self.reject))
        self.confirm = button("添加所选" if source else "设为主窗口", role="primary", handler=self.accept)
        footer.addWidget(self.confirm)
        box.addLayout(footer)
        self.search.textChanged.connect(self.filter)
        self.same.toggled.connect(self.filter)
        self.refresh()

    def refresh(self):
        try:
            self.windows = [w for w in window_list() if w.hwnd not in self.excluded]
        except WINDOW_ERRORS:
            self.windows = []
            self.table.setRowCount(0)
            self.summary.setText("获取窗口失败，请刷新。")
            self.confirm.setEnabled(False)
            return
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.windows))
        for index, w in enumerate(self.windows):
            size = f"{w.size[0]} × {w.size[1]}"
            values = (w.title, os.path.basename(w.program) or f"PID {w.pid}", size, str(w.hwnd))
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if col == 0 and self.source:
                    item.setCheckState(Qt.Unchecked)
                    # 整行处理单击，避免复选框的原生事件再切换一次。
                    item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
                self.table.setItem(index, col, item)
        self.table.blockSignals(False)
        self.filter()

    def filter(self):
        query = self.search.text().strip().casefold()
        for i, w in enumerate(self.windows):
            match = query in (w.title + " " + w.description).casefold()
            if self.same.isChecked() and w.program.casefold() != self.source.program.casefold():
                match = False
            self.table.setRowHidden(i, not match)
        self.update_choice()

    def toggle(self, index, col):
        item = self.table.item(index, 0)
        item.setCheckState(Qt.Unchecked if item.checkState() else Qt.Checked)

    def select_all(self):
        indexes = [i for i in range(len(self.windows)) if not self.table.isRowHidden(i)]
        checked = all(self.table.item(i, 0).checkState() for i in indexes)
        self.table.blockSignals(True)
        for i in indexes:
            self.table.item(i, 0).setCheckState(Qt.Unchecked if checked else Qt.Checked)
        self.table.blockSignals(False)
        self.update_choice()

    def selection(self):
        if not self.source:
            i = self.table.currentRow()
            if 0 <= i < len(self.windows) and not self.table.isRowHidden(i):
                return [self.windows[i]]
            return []
        return [
            w for i, w in enumerate(self.windows)
            if not self.table.isRowHidden(i) and self.table.item(i, 0).checkState()
        ]

    def update_choice(self):
        count = len(self.selection())
        visible = sum(not self.table.isRowHidden(i) for i in range(len(self.windows)))
        self.summary.setText(f"已选 {count} / {visible}" if visible else "没有匹配的窗口")
        self.confirm.setEnabled(count > 0)


class DragPicker(QPushButton):
    picked = pyqtSignal(object)

    def __init__(self):
        super().__init__(" 拖取")
        self.setProperty("symbol", ("target", "", 18))
        self.setIconSize(QSize(18, 18))
        self.setFixedSize(84, 36)
        self.setToolTip("按住左键拖至目标窗口后松开，单击可打开窗口列表。")
        self.setCursor(Qt.CrossCursor)
        decorate(self)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton:
            self.grabMouse(QCursor(Qt.CrossCursor))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.releaseMouse()
            if not self.rect().contains(event.pos()):
                self.setDown(False)
                self.picked.emit(window_under_cursor())
                return
        super().mouseReleaseEvent(event)


class SyncPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window, self.runtime = window, window.runtime
        self.source = None
        self.targets = {}
        self.selected = set()
        self.rows = {}
        panels = row(self, gap=13)
        left, right = frame(), frame()
        panels.addWidget(left, 58)
        panels.addWidget(right, 42)
        choices = column(left, (18, 16, 18, 14), 11)
        main = row(gap=8)
        main.addWidget(label("主窗口", "section"))
        main.addStretch()
        self.choose = button("选择窗口", height=36, handler=lambda: self.browse(False))
        self.pick = DragPicker()
        self.pick.clicked.connect(lambda: self.browse(False))
        self.pick.picked.connect(self.set_source)
        main.addWidget(self.choose)
        main.addWidget(self.pick)
        choices.addLayout(main)
        source = frame("soft")
        src = row(source, (14, 12, 14, 12), 11)
        src.addWidget(glyph("target", 25))
        details = column(gap=4)
        self.name = Elided("尚未选择主窗口", "selected")
        self.info = Elided("从列表选择，或按住「拖取」拖到目标窗口。", "tiny")
        details.addWidget(self.name)
        details.addWidget(self.info)
        src.addLayout(details, 1)
        choices.addWidget(source)
        choices.addSpacing(3)
        group = row(gap=8)
        group.addWidget(label("跟随窗口", "section"))
        self.count = label("0", "badge", True)
        group.addWidget(self.count)
        group.addStretch()
        self.add = button("批量添加", height=36, handler=lambda: self.browse(True))
        self.drag = DragPicker()
        self.drag.clicked.connect(lambda: self.browse(True))
        self.drag.picked.connect(lambda item: self.add_targets([item]))
        group.addWidget(self.add)
        group.addWidget(self.drag)
        choices.addLayout(group)
        self.empty = label("添加需要跟随点击的窗口\n可一次勾选多个同程序窗口", "muted", True)
        choices.addWidget(self.empty, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self.listing = column(content, (0, 0, 4, 0), 3)
        self.scroll.setWidget(content)
        choices.addWidget(self.scroll, 1)
        choices.addWidget(line())
        bottom = row(gap=12)
        self.select_all = QCheckBox("全选")
        self.select_all.clicked.connect(self.toggle_all)
        bottom.addWidget(self.select_all)
        bottom.addStretch()
        self.remove_all = button("清空列表", role="link", height=32, handler=self.clear_targets)
        bottom.addWidget(self.remove_all)
        choices.addLayout(bottom)

        controls = column(right, (19, 16, 19, 18), 7)
        heading = row(gap=8)
        heading.addWidget(glyph("sync", 24))
        heading.addWidget(label("同步设置", "section"))
        heading.addStretch()
        self.status = label("未启用", "blue")
        heading.addWidget(self.status)
        controls.addLayout(heading)
        controls.addStretch()
        controls.addWidget(label("同步内容", "bold"))
        self.buttons = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(9)
        for i, (key, text) in enumerate(
            (("left", "左键"), ("right", "右键"), ("middle", "中键"), ("wheel", "滚轮"))
        ):
            check = QCheckBox(text)
            check.setChecked(i < 2)
            check.toggled.connect(self.sync)
            grid.addWidget(check, i // 2, i % 2)
            self.buttons[key] = check
        controls.addLayout(grid)
        controls.addStretch()
        self.scale = Combo(["按比例换算", "保留原像素"], height=36)
        self.route = Combo(["自动选择控件", "仅顶层窗口"], height=36)
        self.key = Combo(FUNCTION_KEYS, "F8", 36, keyboard=True)
        for name, field in (("点击坐标", self.scale), ("接收位置", self.route), ("暂停 / 继续", self.key)):
            pair = row(gap=8)
            pair.addWidget(label(name))
            pair.addStretch()
            field.setFixedWidth(166)
            pair.addWidget(field)
            controls.addLayout(pair)
        controls.addStretch()
        controls.addWidget(line())
        self.stats = Elided("已投递 0 条   ·   失败或跳过 0 条", "caption")
        controls.addWidget(self.stats)
        self.latency = label("最近分发耗时   —", "caption")
        self.latency.setToolTip("从点击入队到完成本次分发，不含目标程序的处理时间。")
        controls.addWidget(self.latency)
        hint = label("仅主窗口在前台时转发。按 Esc 停止。部分游戏可能忽略后台消息。", "tiny")
        hint.setWordWrap(True)
        controls.addWidget(hint)
        controls.addStretch()
        actions = row(gap=9)
        self.pause = button("暂停", height=46, handler=self.runtime.pause_sync)
        self.toggle = button(" 启动同步", "power", "primary", 46, self.start_or_stop, 22)
        self.toggle.setProperty("large", True)
        actions.addWidget(self.pause)
        actions.addWidget(self.toggle, 1)
        controls.addLayout(actions)

    def browse(self, followers):
        dialog = WindowDialog(
            self,
            self.source if followers else None,
            [self.source.hwnd, *self.targets] if followers else (),
        )
        if dialog.exec_() == QDialog.Accepted:
            items = dialog.selection()
            if followers:
                self.add_targets(items)
            elif items:
                self.set_source(items[0])
        dialog.deleteLater()

    def set_source(self, item):
        if not item or not item.valid():
            self.window.notice("请拖到其他应用的有效窗口。")
            return
        self.source = item
        self.name.set_full(item.title)
        self.info.set_full(item.description)
        self.remove(item.hwnd)

    def add_targets(self, items):
        for item in items:
            if not item or not item.valid():
                self.window.notice("窗口不可用，请重新选择。")
            elif item.hwnd == self.source.hwnd or item.hwnd in self.targets:
                self.window.notice("不能添加主窗口或重复的跟随窗口。")
            else:
                self.targets[item.hwnd] = item
                self.selected.add(item.hwnd)
        self.rebuild()

    def clear_targets(self):
        self.targets.clear()
        self.selected.clear()
        self.rebuild()

    def remove(self, hwnd):
        self.targets.pop(hwnd, None)
        self.selected.discard(hwnd)
        self.rebuild()

    def rebuild(self):
        clear(self.listing)
        self.rows.clear()
        for hwnd, item in self.targets.items():
            card = frame("row")
            entry = row(card, (6, 6, 2, 6), 9)
            check = QCheckBox()
            check.setChecked(hwnd in self.selected)
            check.clicked.connect(lambda on, handle=hwnd: self.select(handle, on))
            entry.addWidget(check)
            details = column(gap=3)
            details.addWidget(Elided(item.title, "bold"))
            details.addWidget(Elided(item.description, "tiny"))
            entry.addLayout(details, 1)
            status = label("就绪", "tiny")
            entry.addWidget(status)
            remove = button("", "close", "plain", 30, lambda _, h=hwnd: self.remove(h), 15, "移除")
            entry.addWidget(remove)
            self.listing.addWidget(card)
            self.rows[hwnd] = check, status, remove
        self.listing.addStretch()
        self.sync()

    def select(self, hwnd, on):
        if on:
            self.selected.add(hwnd)
        else:
            self.selected.discard(hwnd)
        self.sync()

    def toggle_all(self, checked):
        self.selected = set(self.targets) if checked else set()
        for check, _, _ in self.rows.values():
            check.setChecked(checked)
        self.sync()

    def start_or_stop(self):
        if self.runtime.synchronizer:
            self.runtime.stop_sync()
            return
        targets = [w for h, w in self.targets.items() if h in self.selected]
        buttons = [k for k, button in self.buttons.items() if button.isChecked()]
        if not (self.source and targets and buttons):
            return
        if not self.source.valid() or not all(w.valid() for w in targets):
            self.window.notice("有窗口已失效，请重新选择或取消勾选。")
            return
        worker = SyncWorker(
            self.source, targets, buttons,
            scaled=self.scale.currentIndex() == 0, children=self.route.currentIndex() == 0,
        )
        worker.progress.connect(self.progress)
        if self.runtime.begin_sync(worker, self.key.currentText()):
            self.progress("等待主窗口置前", {})
            for hwnd, (_, status, _) in self.rows.items():
                status.setText("就绪" if hwnd in self.selected else "未参与")
                status.setToolTip("")

    def progress(self, status, counts, dispatch_ms=-1.0):
        self.status.setText(status)
        sent = errors = 0
        for hwnd, (text, delivered, failed) in counts.items():
            sent += delivered
            errors += failed
            if hwnd in self.rows:
                state = self.rows[hwnd][1]
                state.setText(text)
                state.setToolTip(f"已投递 {delivered} 条，失败或跳过 {failed} 条")
        self.stats.set_full(f"已投递 {sent} 条   ·   失败或跳过 {errors} 条")
        delay = "—" if dispatch_ms < 0 else f"{dispatch_ms:.2f} ms"
        self.latency.setText("最近分发耗时   " + delay)

    def sync(self):
        idle = self.runtime.state == State.IDLE
        worker = self.runtime.synchronizer
        fields = (self.choose, self.pick, self.scale, self.route, self.key, *self.buttons.values())
        for field in fields:
            field.setEnabled(idle)
        self.add.setEnabled(idle and self.source is not None)
        self.drag.setEnabled(self.add.isEnabled())
        self.empty.setVisible(not self.targets)
        self.scroll.setVisible(bool(self.targets))
        self.count.setText(f"{len(self.selected)} / {len(self.targets)}")
        self.select_all.setEnabled(idle and bool(self.targets))
        self.select_all.setChecked(bool(self.targets) and len(self.selected) == len(self.targets))
        self.remove_all.setEnabled(idle and bool(self.targets))
        for check, _, remove in self.rows.values():
            check.setEnabled(idle)
            remove.setEnabled(idle)
        self.pause.setVisible(worker is not None)
        self.pause.setText("继续" if worker and worker.paused.is_set() else "暂停")
        self.toggle.setText(" 停止同步" if worker else " 启动同步")
        has_input = any(b.isChecked() for b in self.buttons.values())
        ready = bool(self.source and self.selected and has_input)
        self.toggle.setEnabled(not worker.stop.is_set() if worker else idle and ready)
