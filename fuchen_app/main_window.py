"""Fuchen 主窗口。所有任务经过同一个 Runtime，选中和导入都不触发执行。"""

import ctypes
import os
import time
import winsound
from ctypes.wintypes import MSG
from dataclasses import dataclass
from datetime import datetime

from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

from . import VERSION
from .config_store import Playback, Store, local_path, write_json
from .runtime import Runtime, State
from .script_workers import MAX_SCHEDULE_LATENESS, Task, event_key
from .scripts import Library, Script, save_unique
from .views.click_speed import ClickSpeedTest
from .views.devices import DevicePage
from .views.icons import icon
from .views.library import LibraryPage, StepsDialog
from .views.settings import SettingsPage
from .views.shell import PAGES, Notice, Sidebar, TaskBar, TitleBar
from .views.sync_page import SyncPage
from .views.tools import ToolsPage
from .views.widgets import (
    button,
    colors,
    column,
    decorate,
    label,
    row,
    stylesheet,
)
from .views.workbench import Workbench


@dataclass(frozen=True)
class Appointment:
    script: Script
    options: Playback
    at: int


class MainWindow(QWidget):
    def __init__(self, store=None, runtime=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint)
        self.setObjectName("window")
        self.setWindowTitle(f"Fuchen {VERSION}")
        self.setWindowIcon(icon("logo", "", 48))
        self.setMinimumSize(960, 610)
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1120, area.width()), min(700, area.height()))
        self.store = store or Store()
        self.library = Library(self.store)
        self.runtime = runtime or Runtime(self.store.prefs)
        self.scheduled = None
        self.schedule_timer = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer)
        self.schedule_timer.timeout.connect(self._schedule_tick)
        self.pending = None
        self.pending_error = ""
        self.quitting = self.close_requested = False
        self.tray = None
        QApplication.instance().setStyleSheet(stylesheet(self.store.prefs.dark))
        outer = row(self, 1)
        self.sidebar = Sidebar(self)
        outer.addWidget(self.sidebar)
        main = column()
        outer.addLayout(main, 1)
        self.bar = TitleBar(self)
        main.addWidget(self.bar)
        title = row(margin=(27, 0, 25, 0), gap=9)
        self.heading = label("工作台", "title")
        self.heading.setFixedHeight(83)
        title.addWidget(self.heading)
        title.addStretch()
        self.schedule_status = button(
            " 取消定时", "timer", "link", 37, self.cancel_schedule, 20, "取消定时回放"
        )
        self.schedule_status.hide()
        title.addWidget(self.schedule_status)
        self.sync_status = button(
            " 同步器已启用", "sync", "link", 37, lambda: self.show_page(self.pages.indexOf(self.syncer))
        )
        title.addWidget(self.sync_status)
        self.device_status = button(
            " ESP32 未连接", "device", "quiet", 37, lambda: self.show_page(2), 21, "打开设备管理"
        )
        title.addWidget(self.device_status)
        main.addLayout(title)
        body = row(margin=(14, 0, 14, 19))
        self.pages = QStackedWidget()
        body.addWidget(self.pages)
        main.addLayout(body, 1)
        self.toast = Notice(self)
        self.hud = TaskBar()
        self.click_test = ClickSpeedTest(self)
        self.home = Workbench(self)
        self.scripts = LibraryPage(self)
        self.devices = DevicePage(self)
        self.syncer = SyncPage(self)
        self.tools = ToolsPage(self)
        self.settings = SettingsPage(self)
        self.all_pages = (
            self.home, self.scripts, self.devices, self.syncer, self.tools, self.settings
        )
        for page in self.all_pages:
            self.pages.addWidget(page)
        self.runtime.changed.connect(self.sync)
        self.runtime.failed.connect(self.notice)
        self.runtime.requested.connect(self.hotkey)
        self.runtime.phase.connect(self._phase)
        self.runtime.finished.connect(self._finished)
        self.runtime.bind_idle()
        self.sidebar.select(0)
        self.refresh()
        self.sync()
        if self.store.warning:
            self.notice(self.store.warning)

    def theme(self):
        QApplication.instance().setStyleSheet(stylesheet(self.store.prefs.dark))
        for w in self.findChildren((QLabel, QPushButton)):
            decorate(w)
        self.scripts.search_action.setIcon(icon("search", colors["sub"], 22))

    def sync(self):
        rt = self.runtime
        self.sync_status.setVisible(rt.synchronizer is not None)
        if rt.synchronizer:
            self.sync_status.setText(" 同步已暂停" if rt.synchronizer.paused.is_set() else " 同步器已启用")
        if rt.state == State.DEVICE:
            text = "正在" + (self.devices.action or "操作设备")
        elif rt.board.name:
            active = (rt.job and rt.job.options.hardware) or (
                rt.repeater and rt.repeater.board and rt.state == State.CLICKING
            )
            text = f"ESP32  ·  {rt.board.name}" + (" 执行中" if active else " 已连接")
        else:
            text = "ESP32 未连接"
        self.device_status.setText(" " + text)
        self.device_status.setObjectName("link" if rt.board.name else "quiet")
        self.device_status.style().polish(self.device_status)
        decorate(self.device_status)
        for page in self.all_pages:
            page.sync()

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        self.heading.setText(PAGES[index][0])
        self.sidebar.select(index)
        if index in (0, 1):
            self.refresh()

    def open_click_test(self):
        self.click_test.showNormal()
        self.click_test.raise_()
        self.click_test.activateWindow()

    def refresh(self):
        try:
            self.library.refresh()
        except (ValueError, OSError) as exc:
            self.library.entries = []
            self.notice(f"无法读取脚本目录。{exc}")
        self.home.refresh()
        self.scripts.filter()

    def persist(self):
        try:
            self.store.save()
            return True
        except (OSError, ValueError) as exc:
            self.notice(f"设置仅本次有效，未能写入磁盘。{exc}")
            return False

    def notice(self, text, actions=()):
        if self.pending:
            self._pending_notice()
        else:
            self.toast.display(text, actions)

    def open_folder(self, path=None):
        try:
            folder = local_path(path or self.store.folder)
            folder.mkdir(exist_ok=True, parents=True)
            os.startfile(str(folder))
        except (ValueError, OSError) as exc:
            self.notice(f"无法打开目录。{exc}")

    def select_script(self, path):
        if not path:
            return
        self.scripts.current = path
        if self.scripts.search.text().strip().casefold() not in path.name.casefold():
            self.scripts.search.clear()
        self.library.touch(path)
        self.persist()
        self.show_page(1)
        for item in self.scripts.rows:
            if item.path == path:
                self.scripts.scroll.ensureWidgetVisible(item)
                break

    def steps(self, path):
        try:
            StepsDialog(self, Script.read(path)).exec_()
        except (ValueError, OSError) as exc:
            self.notice(str(exc))
            self.refresh()

    def import_script(self):
        source, _ = QFileDialog.getOpenFileName(
            self, "打开或导入本地脚本", str(self.store.root), f"Fuchen {VERSION} 脚本 (*.json)"
        )
        if not source:
            return
        try:
            script = Script.read(source)
            existing = script.path.parent == self.store.folder
            if not existing or self.library.needs_review(script):
                caption = "确认并打开" if existing else "确认导入"
                if StepsDialog(self, script, caption).exec_() != QDialog.Accepted:
                    return
                if not existing:
                    path = save_unique(self.store.folder, script.payload(), script.path.stem)
                    script = Script.read(path)
                self.library.approve(script)
            self.select_script(script.path)
        except (ValueError, OSError) as exc:
            self.notice(f"无法打开脚本。{exc}")

    def rename(self, path):
        value, ok = QInputDialog.getText(self, "重命名脚本", "脚本名称", text=path.stem)
        if ok:
            try:
                new = self.library.rename(path, value)
                self.select_script(new)
            except (OSError, ValueError) as exc:
                self.notice(f"重命名失败。{exc}")

    def duplicate(self, path):
        try:
            script = Script.read(path)
            new = save_unique(self.store.folder, script.payload(), path.stem + " 副本")
            if not self.library.needs_review(script):
                self.library.approve(Script.read(new))
            self.select_script(new)
        except (OSError, ValueError) as exc:
            self.notice(f"复制失败。{exc}")

    def set_click_key(self, value):
        self.settings.change_key("click_key", value)

    def hotkey(self, mode):
        if mode == "录制":
            self.record()
        elif self.scripts.current:
            self.play(self.scripts.current)
        else:
            self.restore()
            self.notice("请先在脚本库选择脚本。")

    def record(self):
        if self.pending:
            self._pending_notice()
            return
        self.start(Task("录制", options=Playback(delay=self.store.prefs.countdown)))

    def play(self, path, *, at=None):
        if not path or self.runtime.state != State.IDLE:
            return
        if at is not None and (self.scheduled or self.pending):
            self.notice("请先取消已有定时或处理未保存的录制。")
            return
        try:
            script = Script.read(path)
            options = self.library.options(path)
            if options.hardware:
                if not self.runtime.board.modern:
                    self.restore()
                    self.notice(
                        "硬件回放需要连接 Fuchen HID 3。", [("设备管理", lambda: self.show_page(2))]
                    )
                    return
            else:
                for event in script.records:
                    if event["type"] == "keyboard":
                        event_key(event["details"])
            if self.library.needs_review(script):
                self.restore()
                caption = "确认并预约" if at is not None else "确认并回放"
                if StepsDialog(self, script, caption).exec_() != QDialog.Accepted:
                    return
                self.library.approve(script)
            if at is not None:
                if at <= time.time():
                    self.notice("预约时间已过，请重新设置。")
                    return
                self.scheduled = Appointment(script, options, at)
                stamp = datetime.fromtimestamp(at).strftime("%m-%d %H:%M:%S")
                self.schedule_status.setText(f" {stamp}  ·  取消定时")
                output = "ESP32 硬件" if options.hardware else "软件模拟"
                self.schedule_status.setToolTip(
                    f"{script.path.name}  ·  {stamp}\n"
                    f"{output}  ·  {options.count} 次  ·  {options.speed}×  ·  {options.stop} 停止\n"
                    "点击取消定时"
                )
                self.schedule_status.show()
                self.scripts.sync()
                self.persist()
                self.notice(f"已预约 {script.path.name}，将在 {stamp} 开始回放。")
                self._schedule_tick()
                return
            self.library.touch(path)
            self.persist()
            self.start(Task("回放", options=options, script=script, board=self.runtime.board))
        except (ValueError, OSError) as exc:
            self.notice(f"无法回放。{exc}")
            self.refresh()

    def _clear_schedule(self):
        self.schedule_timer.stop()
        self.scheduled = None
        self.schedule_status.hide()
        self.scripts.sync()

    def cancel_schedule(self):
        if self.scheduled:
            self._clear_schedule()
            self.notice("已取消定时回放。")

    def _schedule_tick(self):
        plan = self.scheduled
        if not plan:
            return
        now = time.time()
        waiting = plan.at - plan.options.delay - now
        if waiting > 0:
            # 定期按本机时钟重新计算，避免长定时溢出或休眠后误触发。
            self.schedule_timer.start(min(1000, int(waiting * 1000) + 1))
            return
        self._clear_schedule()
        try:
            if now - plan.at > MAX_SCHEDULE_LATENESS:
                raise ValueError("已错过预约时间。")
            if (
                self.runtime.state != State.IDLE
                or self.pending
                or QApplication.activeModalWidget()
                or QApplication.activePopupWidget()
            ):
                raise ValueError("准备回放时有其他任务或对话框。")
            if plan.script.path.parent != self.store.folder or self.library.needs_review(plan.script):
                raise ValueError("脚本目录或确认记录已改变。")
            if plan.options.hardware and not self.runtime.board.modern:
                raise ValueError("Fuchen HID 3 未连接。")
            self.start(
                Task(
                    "回放",
                    options=plan.options,
                    script=plan.script,
                    board=self.runtime.board,
                    scheduled_at=plan.at,
                )
            )
        except (ValueError, OSError) as exc:
            self.notice(f"已跳过定时回放。{exc}")

    def start(self, job):
        if self.runtime.state != State.IDLE:
            self.notice("请先结束当前任务或实时查看。")
            return
        self.toast.hide()
        self.was_maximized = self.isMaximized()
        self.showMinimized()
        self.hud.begin("硬件回放" if job.options.hardware else job.mode, job.options.stop)
        self.runtime.start(job)

    def _beep(self):
        if self.store.prefs.sound:
            try:
                winsound.MessageBeep(winsound.MB_OK)
            except RuntimeError:
                pass

    def _phase(self, mode, number):
        self.hud.phase(self.hud.mode if mode == "回放" else mode, number)
        if mode != "倒计时" and number == 1:
            self._beep()

    def _finished(self, job):
        self.hud.finish()
        self.restore()
        if job.started_work and getattr(job, "scheduled_at", None) is not None:
            self.library.touch(job.script.path)
            self.persist()
        if job.started_work:
            self._beep()
        if job.mode == "录制" and job.result and job.result["records"]:
            self._save_recording(job.result, job.error)
        elif job.error:
            self.notice(f"{job.mode}失败。{job.error}")
        elif not job.started_work:
            self.notice("已取消" + job.mode + "。")
        elif job.mode == "录制":
            self.notice("没有录到操作，未创建空脚本。")
        else:
            self.refresh()
            self.notice(job.mode + ("已停止。" if job.stop.is_set() else "已完成。"))
        if self.close_requested:
            self.close_requested = False
            if not self.pending:
                self.close()

    def _save_recording(self, payload, warning=""):
        try:
            path = save_unique(self.store.folder, payload)
        except (OSError, ValueError) as exc:
            self.pending = payload
            self.pending_error = str(exc)
            self._pending_notice()
            return
        self._saved(path, warning)

    def _saved(self, path, warning=""):
        self.pending = None
        self.toast.hide()
        actions = []
        try:
            in_library = path.parent == self.store.folder
        except (OSError, ValueError):
            in_library = False
        if in_library:
            try:
                self.library.approve(Script.read(path))
            except (OSError, ValueError) as exc:
                self.notice(f"已保存，但读取失败。{exc}")
                return
            self.library.touch(path)
            self.persist()
            self.scripts.search.clear()
            self.scripts.current = path
            self.refresh()
            actions.append(("重命名", lambda: self.rename(path)))
        actions.append(("打开文件夹", lambda: self.open_folder(path.parent)))
        self.notice(("录制中断，已保存部分记录 " if warning else "已保存  ") + path.name, actions)

    def _pending_notice(self):
        self.toast.display(
            "录制未保存。" + self.pending_error,
            [
                ("重试", lambda: self._save_recording(self.pending)),
                ("另存为", self.save_as),
                ("放弃", self.discard),
            ],
            sticky=True,
        )

    def save_as(self):
        name, _ = QFileDialog.getSaveFileName(self, "另存录制", "录制.json", "键鼠脚本 (*.json)")
        if name:
            try:
                path = local_path(name)
                if path.suffix.lower() != ".json":
                    raise ValueError("请选用 .json 文件名。")
                write_json(path, self.pending)
                self._saved(path)
                return
            except (OSError, ValueError) as exc:
                self.pending_error = (
                    "该文件已存在，请更换文件名。" if isinstance(exc, FileExistsError) else str(exc)
                )
        self._pending_notice()

    def discard(self):
        if (
            QMessageBox.question(
                self,
                "未保存的录制",
                "确定放弃本次录制？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.pending = None
            self.toast.hide()
        else:
            self._pending_notice()

    def restore(self):
        if self.tray:
            self.tray.hide()
        if self.isMaximized() or (self.isMinimized() and getattr(self, "was_maximized", False)):
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self):
        self.quitting = True
        self.close()

    def _minimize_to_tray(self):
        if self.tray is None:
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip(self.windowTitle())
            menu = QMenu(self)
            menu.addAction("打开 Fuchen", self.restore)
            menu.addAction("退出", self._quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: self.restore() if reason == QSystemTrayIcon.Trigger else None
            )
        self.tray.show()
        self.hide()

    def closeEvent(self, event):
        if self.runtime.state == State.DEVICE:
            event.ignore()
            self.notice("设备操作正在进行，请等待完成后退出。")
            return
        if self.tools.mask.timer.isActive():
            self.tools.mask.close()
        if self.runtime.job:
            event.ignore()
            self.close_requested = True
            self.runtime.job.stop.set()
            return
        if self.pending:
            event.ignore()
            self.restore()
            self._pending_notice()
            return
        self.click_test.close()
        self.runtime.stop_sync()
        self.runtime.disable()
        if not self.quitting and self.store.prefs.tray and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self._minimize_to_tray()
            return
        if self.tray:
            self.tray.hide()
        self._clear_schedule()
        self.runtime.shutdown()
        self.hud.close()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "heading"):
            self.heading.setFixedHeight(max(53, min(83, self.height() - 570)))
        if hasattr(self, "toast"):
            self.toast.reposition()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange and hasattr(self, "bar"):
            b = self.bar.maximum
            b.setProperty("symbol", ("restore" if self.isMaximized() else "max", "", 15))
            b.setToolTip("还原" if self.isMaximized() else "最大化")
            decorate(b)
        super().changeEvent(event)

    def nativeEvent(self, event_type, message):
        # Windows 非客户区命中测试，保留无边框窗口的四边和四角缩放。
        if event_type == b"windows_generic_MSG" and not self.isMaximized():
            msg = MSG.from_address(int(message))
            if msg.message == 0x84:
                x = ctypes.c_short(msg.lParam & 0xFFFF).value
                y = ctypes.c_short(msg.lParam >> 16).value
                rect = ctypes.wintypes.RECT()
                ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(msg.hWnd), ctypes.byref(rect))
                edge = round(6 * self.devicePixelRatioF())
                col = 0 if x < rect.left + edge else 2 if x >= rect.right - edge else 1
                idx = 0 if y < rect.top + edge else 2 if y >= rect.bottom - edge else 1
                hit = ((13, 12, 14), (10, 0, 11), (16, 15, 17))[idx][col]
                if hit:
                    return True, hit
        return super().nativeEvent(event_type, message)
