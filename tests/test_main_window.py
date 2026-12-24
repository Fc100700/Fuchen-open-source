"""临时目录 + 隐藏的 Qt 窗口。替身接管全局按键和输入设备。"""

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PyQt5.QtCore import QDateTime, QEvent, QFile, QObject, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QLabel, QPushButton, QSpinBox
from pynput import keyboard, mouse

from Fuchen import create_app, MainWindow
from fuchen_app import VERSION
from fuchen_app.config_store import Store, write_json
from fuchen_app.runtime import Runtime, State
from fuchen_app.script_workers import Task
from fuchen_app.scripts import Script, save_unique
from fuchen_app.views.information import DOCUMENTS, InformationDialog
from fuchen_app.views.library import ScheduleDialog, StepsDialog
from fuchen_app.views.sync_page import WindowDialog
from fuchen_app.window_sync import Window
from fuchen_app.views.widgets import Combo
from fuchen_app.views.screen_mask import WindowInfo, target_rect

PAYLOAD = dict(
    meta=dict(
        version=2, screen=dict(left=0, top=0, width=800, height=600, coordinate_system="virtual_screen")
    ),
    records=[
        dict(type="mouse", action="move", interval=50, details=dict(x=40, y=20, rx=0.05, ry=0.033333))
    ],
)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or create_app(["Fuchen Tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root)
        self.store.prefs.sound = False
        self.keys = Mock()
        runtime = Runtime(self.store.prefs, keys_factory=lambda callback: self.keys)
        self.win = MainWindow(self.store, runtime)
        self.win.setAttribute(Qt.WA_DontShowOnScreen)
        self.win.hud.setAttribute(Qt.WA_DontShowOnScreen)
        self.win.show()
        self.app.processEvents()

    def tearDown(self):
        if self.win.runtime.job:
            self.win.runtime.job.stop.set()
            self.win.runtime.job.wait(1500)
            self.app.processEvents()
        self.win.pending = None
        self.win.quitting = True
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def wait_for(self, condition, seconds=2):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_first_launch_and_pages(self):
        w = self.win
        self.assertEqual(w.pages.currentIndex(), 0)
        self.assertFalse(w.home.recent_rows)
        self.assertEqual(w.runtime.state, State.IDLE)
        self.assertEqual(w.runtime.timer.isActive(), False)
        self.assertEqual(w.home.hotkey.currentText(), "F8")
        w.home._guide()
        self.assertFalse(Store(self.root).prefs.guide)
        w.resize(990, 650)
        for i, b in enumerate(w.sidebar.nav):
            b.click()
            self.app.processEvents()
            self.assertEqual(w.pages.currentIndex(), i)
            for combo in w.pages.currentWidget().findChildren(Combo):
                if combo.isVisible():
                    self.assertTrue(
                        combo.parentWidget().rect().contains(combo.geometry()), combo.currentText()
                    )
        w.settings.update_option("dark", 1)
        self.assertTrue(Store(self.root).prefs.dark)
        self.assertIsNone(w.runtime.job)

    def test_sidebar_pages_and_folder_shortcut(self):
        w = self.win
        pages = (w.home, w.scripts, w.devices, w.syncer, w.tools, w.settings)
        self.assertEqual(w.pages.count(), len(pages))
        buttons = w.sidebar.findChildren(QPushButton, "nav")
        self.assertEqual([b.text().strip() for b in buttons if not b.isCheckable()], ["本地文件夹"])
        for button, page in zip(w.sidebar.nav, pages, strict=True):
            button.click()
            self.assertIs(w.pages.currentWidget(), page)
            self.assertEqual(w.heading.text(), button.text().strip())
            self.assertEqual([b for b in buttons if b.isChecked()], [button])

    def test_task_bar_transparent_corners_and_opaque_panel(self):
        hud = self.win.hud
        self.assertTrue(hud.windowFlags() & Qt.WindowTransparentForInput)
        self.assertTrue(hud.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        for dark, mode in ((False, "录制"), (True, "回放")):
            self.win.settings.update_option("dark", dark)
            hud.begin(mode, "Esc")
            for phase in ("倒计时", mode):
                hud.phase(phase, 1)
                image = hud.grab().toImage()
                for x in (0, image.width() - 1):
                    for y in (0, image.height() - 1):
                        self.assertEqual(image.pixelColor(x, y).alpha(), 0)
                # 防止把整个面板一起变透明，只剩文字和图标。
                self.assertEqual(image.pixelColor(image.width() // 2, 4).alpha(), 255)
            hud.finish()
            self.assertFalse(hud.isVisible())

    def test_notice_contrast_follows_theme_and_action_closes_it(self):
        w, toast = self.win, self.win.toast
        action = Mock()
        w.notice("已保存  示例.json", [("重命名", action)])
        link = toast.findChild(QPushButton, "link")
        for dark in (False, True):
            w.settings.update_option("dark", dark)
            background = toast.palette().window().color().lightness()
            for brush in (w.palette().window(), toast.text.palette().windowText(), link.palette().buttonText()):
                self.assertGreater(abs(background - brush.color().lightness()), 100)
        link.click()
        action.assert_called_once_with()
        self.assertFalse(toast.isVisible())
        self.assertFalse(toast.timer.isActive())

    def test_notice_replacement_and_resize_during_slide(self):
        w, toast = self.win, self.win.toast
        with patch.object(QApplication, "isEffectEnabled", return_value=True):
            w.notice("已复制。")
            start = toast.pos()
            short_width = toast.width()
            toast.slide.setCurrentTime(toast.slide.duration())
            self.assertLess(toast.y(), start.y())
            self.assertTrue(toast.timer.isActive())
            message = "录制未保存。" + "目录无法写入。" * 10
            toast.display(message, [("重试", Mock())], sticky=True)
            w.resize(960, 610)
            self.app.processEvents()
            self.assertGreater(toast.width(), short_width)
            self.assertTrue(w.rect().contains(toast.geometry()))
            self.assertFalse(toast.timer.isActive())
            self.assertNotEqual(toast.text.text(), message)
            self.assertEqual(toast.text.toolTip(), message)
            visible = [b.text() for b in toast.findChildren(QPushButton) if b.isVisible()]
            self.assertEqual(visible, ["重试"])

    def test_version_documents_and_unbound_update(self):
        w = self.win
        w.resize(960, 610)
        w.show_page(w.pages.indexOf(w.settings))
        self.app.processEvents()
        self.assertEqual(self.app.applicationVersion(), VERSION)
        self.assertEqual(w.windowTitle(), f"Fuchen {VERSION}")
        version = w.sidebar.findChild(QLabel, "buildVersion")
        self.assertEqual(version.text(), VERSION)
        self.assertGreaterEqual(version.width(), version.fontMetrics().horizontalAdvance(VERSION))
        self.assertTrue(w.device_status.isVisible())
        self.assertNotIn("仅在本机运行", [item.text() for item in w.findChildren(QLabel)])
        self.assertIn(VERSION, [item.text() for item in w.settings.findChildren(QLabel)])
        update = w.settings.check_update
        self.assertTrue(update.isVisible())
        self.assertFalse(update.isEnabled())
        self.assertEqual(update.receivers(update.clicked), 0)
        links = {btn.text(): btn for btn in w.settings.findChildren(QPushButton)}
        opened = []
        with patch.object(InformationDialog, "exec_", lambda doc: opened.append(doc)):
            for title in DOCUMENTS:
                links[title].click()
        for dialog, sections in zip(opened, DOCUMENTS.values(), strict=True):
            self.assertTrue(dialog.text.isReadOnly())
            self.assertFalse(hasattr(dialog, "consent"))
            self.assertIn(sections[0][0], dialog.text.toPlainText())

    def test_click_speed_counts_only_during_test_and_locks_final_score(self):
        w = self.win
        test = w.click_test
        test.setAttribute(Qt.WA_DontShowOnScreen)
        w.home.speed_test.click()
        self.assertTrue(test.isVisible())
        self.assertFalse(test.isModal())
        self.assertEqual(test.duration.value(), 10)
        self.assertEqual((test.duration.minimum(), test.duration.maximum()), (1, 3600))
        height = test.target.height()
        test.resize(test.width(), test.height() + 120)
        self.app.processEvents()
        self.assertGreater(test.target.height(), height)
        test.duration.setValue(2)
        with patch("fuchen_app.views.click_speed.monotonic", return_value=100) as clock:
            QTest.mouseClick(test.target, Qt.LeftButton)
            self.assertFalse(test.duration.isEnabled())
            self.assertEqual(test.count.text(), "0")
            clock.return_value = 100.5
            QTest.mouseClick(test.target, Qt.RightButton)
            QTest.mouseClick(test.target, Qt.LeftButton)
            QTest.mouseClick(test.target, Qt.LeftButton)
            self.assertEqual(test.count.text(), "2")
            self.assertEqual(test.speed.text(), "4.00")
            self.assertEqual(test.remaining.text(), "1.5")
            w.show_page(w.pages.indexOf(w.tools))
            w.tools.speed_test.click()
            self.assertTrue(test.timer.isActive())
            # 模拟定时器回调滞后，超时点击不能计入，也不能自动开始下一轮。
            clock.return_value = 102.3
            QTest.mouseClick(test.target, Qt.LeftButton)
            QTest.mouseClick(test.target, Qt.LeftButton)
            self.assertFalse(test.timer.isActive())
            self.assertEqual(test.remaining.text(), "0.0")
            self.assertEqual(test.count.text(), "2")
            self.assertEqual(test.speed.text(), "1.00")
            self.assertTrue(test.duration.isEnabled())
        self.assertEqual(w.runtime.state, State.IDLE)
        test.reset_btn.click()
        self.assertEqual(test.count.text(), "0")
        self.assertEqual(test.speed.text(), "0.00")
        self.assertEqual(test.remaining.text(), "2.0")

    def test_click_speed_timeout_reset_and_close(self):
        test = self.win.click_test
        test.setAttribute(Qt.WA_DontShowOnScreen)
        self.win.open_click_test()
        test.duration.setValue(1)
        test.target.click()
        self.wait_for(lambda: not test.timer.isActive())
        self.assertEqual(test.speed.text(), "0.00")
        self.assertFalse(test.target.isEnabled())
        test.duration.setValue(3)
        test.target.click()
        test.target.click()
        test.reset_btn.click()
        self.assertFalse(test.timer.isActive())
        self.assertEqual(test.count.text(), "0")
        test.target.click()
        self.assertTrue(test.timer.isActive())
        test.close()
        self.assertFalse(test.timer.isActive())
        self.assertTrue(test.duration.isEnabled())

    def test_pin_switches_symbol_without_reshowing_or_recreating_window(self):
        class Events(QObject):
            def eventFilter(self, watched, event):
                if event.type() in (QEvent.Show, QEvent.Hide, QEvent.WinIdChange):
                    changes.append(event.type())
                return False

        w, changes, events = self.win, [], Events()
        handle, native_id, geometry = w.windowHandle(), w.winId(), w.geometry()
        w.installEventFilter(events)
        pin = w.bar.pin_button
        for checked in (True, False, True, False):
            pin.click()
            self.app.processEvents()
            self.assertEqual(bool(handle.flags() & Qt.WindowStaysOnTopHint), checked)
            self.assertEqual(pin.property("symbol")[0], "pinned" if checked else "pin")
            self.assertEqual(pin.toolTip(), "取消置顶" if checked else "窗口置顶")
            self.assertEqual(int(w.winId()), int(native_id))
            self.assertEqual(w.geometry(), geometry)
        self.assertEqual(changes, [])

    def test_spinboxes_with_arrow_resources(self):
        w = self.win
        for direction in ("up", "down"):
            self.assertTrue(QFile.exists(f":/icons/arrow-{direction}.svg"))
        self.assertIsInstance(w.home.interval, QDoubleSpinBox)
        for field in (w.scripts.times, w.scripts.delay, w.settings.delay):
            self.assertIsInstance(field, QSpinBox)
        for page, spin in ((0, w.home.interval), (w.pages.indexOf(w.settings), w.settings.delay)):
            w.show_page(page)
            self.app.processEvents()
            initial = spin.value()
            QTest.mouseClick(spin, Qt.LeftButton, pos=QPoint(spin.width() - 13, 9))
            self.assertAlmostEqual(spin.value(), initial + spin.singleStep())
            QTest.mouseClick(spin, Qt.LeftButton, pos=QPoint(spin.width() - 13, 27))
            self.assertAlmostEqual(spin.value(), initial)

    def test_picker_tracks_cursor_without_job_and_exits_on_right_click(self):
        w = self.win
        w.show_page(w.pages.indexOf(w.tools))
        mask = w.tools.mask
        mask.setAttribute(Qt.WA_DontShowOnScreen)
        first = WindowInfo((300, 120), (10, 20), 123, "窗口一", (290, 100, 600, 470))
        second = WindowInfo((620, 780), (30, 40), 456, "窗口二", (590, 740, 840, 880))
        with (
            patch("fuchen_app.views.screen_mask.mouse.Listener") as listener,
            patch("fuchen_app.views.screen_mask.win32api.GetAsyncKeyState", return_value=0),
            patch("fuchen_app.views.screen_mask.window_at_cursor", return_value=first) as detect,
        ):
            w.tools.pick.click()
            self.assertTrue(mask.isVisible())
            self.assertEqual(w.runtime.state, State.PICKING)
            self.assertIsNone(w.runtime.job)
            self.assertFalse(w.hud.isVisible())
            self.assertFalse(w.runtime.enable())
            self.assertFalse(w.home.hero.record.isEnabled())
            self.assertEqual(w.tools.values[0].full, "窗口一")
            detect.return_value = second
            self.wait_for(lambda: w.tools.values[1].full == "456")
            self.assertEqual([v.full for v in w.tools.values], ["窗口二", "456", "620,780", "30,40"])
            self.assertTrue(mask.target.isValid())
            mask._mouse_event(0x0205, None)
            self.wait_for(lambda: w.runtime.state == State.IDLE)
            self.assertFalse(mask.timer.isActive())
            listener.return_value.stop.assert_called_once()
            self.assertFalse(mask.isVisible())

    def test_picker_escape_and_navigation_cleanup(self):
        w = self.win
        w.show_page(w.pages.indexOf(w.tools))
        mask = w.tools.mask
        mask.setAttribute(Qt.WA_DontShowOnScreen)
        with (
            patch("fuchen_app.views.screen_mask.mouse.Listener"),
            patch("fuchen_app.views.screen_mask.window_at_cursor", return_value=None),
            patch("fuchen_app.views.screen_mask.win32api.GetAsyncKeyState", return_value=0) as key,
        ):
            w.tools.pick.click()
            key.return_value = 0x8000
            mask.update_coordinates()
            self.assertEqual(w.runtime.state, State.IDLE)
            key.return_value = 0
            w.tools.pick.click()
            w.show_page(1)
            self.assertEqual(w.runtime.state, State.IDLE)
            self.assertFalse(mask.timer.isActive())
            self.assertIsNone(mask.listener)

    def test_picker_scaling_with_negative_screen_coordinates(self):
        info = WindowInfo((-500, 125), (150, 75), 10, "标题", (-650, 50, -50, 350))
        rect = target_rect(info, QPoint(400, 200), 1.5)
        self.assertEqual(rect.getRect(), (300, 150, 400, 200))

    def test_recents_search_and_options(self):
        paths = [save_unique(self.store.folder, PAYLOAD, f"项目{i}") for i in range(5)]
        self.win.refresh()
        self.assertEqual(len(self.win.home.recent_rows), 3)
        self.win.select_script(paths[0])
        self.assertEqual(self.win.home.recent_rows[0].path, paths[0])
        ui = self.win.scripts
        ui.times.setValue(3)
        ui.speed.setCurrentText("2.0×")
        ui.delay.setValue(1)
        ui.stop.setCurrentText("End")
        ui.search.setText("项目2")
        self.assertEqual(ui.current, paths[2])
        self.assertEqual(len(ui.rows), 1)
        self.assertEqual(ui.times.value(), 1)
        ui.search.clear()
        self.win.select_script(paths[0])
        self.assertEqual(
            (ui.times.value(), ui.speed.currentText(), ui.delay.value(), ui.stop.currentText()),
            (3, "2.0×", 1, "End"),
        )
        self.assertTrue(ui.speed.width() > 140)
        self.assertEqual(Store(self.root).prefs.options[paths[0].name]["count"], 3)
        self.assertIsNone(self.win.runtime.job)

    def test_import_and_modified_script_must_be_reviewed(self):
        external = self.root / "外部.json"
        write_json(external, PAYLOAD)
        with patch(
            "fuchen_app.main_window.QFileDialog.getOpenFileName", return_value=(str(external), "")
        ):
            with patch.object(StepsDialog, "exec_", return_value=QDialog.Rejected):
                self.win.import_script()
                self.assertFalse(self.win.library.entries)
            with patch.object(StepsDialog, "exec_", return_value=QDialog.Accepted):
                self.win.import_script()
        local = self.win.scripts.current
        self.assertEqual(local.parent, self.store.folder)
        self.assertEqual(self.win.pages.currentIndex(), 1)
        self.assertIsNone(self.win.runtime.job)
        self.assertFalse(self.win.library.needs_review(Script.read(local)))
        write_json(
            local, dict(PAYLOAD, records=[dict(PAYLOAD["records"][0], interval=1234)]), replace=True
        )
        with patch.object(StepsDialog, "exec_", return_value=QDialog.Rejected) as review:
            self.win.play(local)
            review.assert_called_once()
        self.assertIsNone(self.win.runtime.job)

    def test_writing_fails_preserves_recording_for_save_as(self):
        new_file = self.root / "找回.json"
        with patch("fuchen_app.main_window.save_unique", side_effect=PermissionError("只读目录")):
            self.win._save_recording(PAYLOAD)
        self.assertIs(self.win.pending, PAYLOAD)
        self.win.close()
        self.assertTrue(self.win.isVisible())
        with patch("fuchen_app.main_window.QFileDialog.getSaveFileName", return_value=("", "")):
            self.win.save_as()
        self.assertIs(self.win.pending, PAYLOAD)
        with patch(
            "fuchen_app.main_window.QFileDialog.getSaveFileName", return_value=(str(new_file), "")
        ):
            self.win.save_as()
        self.assertIsNone(self.win.pending)
        self.assertEqual(Script.read(new_file).records, PAYLOAD["records"])

    def test_empty_recording(self):
        self.win._finished(
            SimpleNamespace(mode="录制", error="", result={"records": []}, started_work=True)
        )
        self.assertFalse(self.store.folder.exists())
        self.assertIn("未创建", self.win.toast.text.full)

    def test_clicker_lifecycle_and_conflicts(self):
        w = self.win
        w.settings.change_key("record_key", "F8")
        self.assertFalse(self.store.prefs.record_key)
        w.set_click_key("F6")
        self.assertIn("F6", w.home.hint.text())
        w.home.group.button(2).click()
        w.home.interval.setValue(0.25)
        self.assertEqual((self.store.prefs.click_button, self.store.prefs.interval), (2, 0.25))
        with patch("fuchen_app.runtime.mouse.Controller") as pointer:
            w.home.toggle.click()
            self.assertEqual(w.runtime.state, State.ARMED)
            self.keys.bind.assert_any_call("连点", "F6")
            self.assertFalse(w.home.hero.record.isEnabled())
            self.assertFalse(w.tools.pick.isEnabled())
            self.assertFalse(w.runtime.start(Task("录制")))
            pointer.return_value.click.assert_not_called()
            w.runtime._key("连点")
            self.assertEqual(w.runtime.state, State.CLICKING)
            w.runtime._click()
            pointer.return_value.click.assert_called_once()
            w.runtime._key("连点")
            self.assertFalse(w.runtime.timer.isActive())
            self.keys.reset_mock()
            w.home.toggle.click()
            self.keys.clear.assert_called()
            self.assertIsNone(w.runtime.pointer)
            self.assertEqual(w.runtime.state, State.IDLE)

    def test_hotkey_register_error_rolls_back(self):
        self.keys.bind.side_effect = (
            lambda mode, key: (_ for _ in ()).throw(ValueError("冲突")) if key else None
        )
        self.win.home.toggle.click()
        self.assertEqual(self.win.runtime.state, State.IDLE)
        self.assertIsNone(self.win.runtime.pointer)
        self.assertTrue(self.win.home.hero.record.isEnabled())

    def test_window_dialog_filters_and_deduplicates(self):
        page = self.win.syncer
        self.win.show_page(self.win.pages.indexOf(page))
        items = [
            Window(i, 2, 3, "Test", f"窗口 {i}", program, (800, 600))
            for i, program in enumerate(("a.exe", "a.exe", "b.exe", "a.exe"), 1)
        ]
        with patch("fuchen_app.views.sync_page.window_list", return_value=items):
            main = WindowDialog(page)
            main.table.selectRow(0)
            self.assertEqual(main.selection(), items[:1])
            dialog = WindowDialog(page, items[0], [1])
            dialog.setAttribute(Qt.WA_DontShowOnScreen)
            dialog.show()
            self.app.processEvents()
            view = dialog.table.viewport()
            QTest.mouseClick(view, Qt.LeftButton, pos=QPoint(8, 15))
            self.assertEqual(dialog.selection(), [items[1]])
            QTest.mouseClick(view, Qt.LeftButton, pos=QPoint(55, 15))
            self.assertEqual(dialog.selection(), [])
            dialog.select_all()
            self.assertEqual(dialog.selection(), [items[1], items[3]])
            dialog.search.setText("窗口 4")
            self.assertEqual(dialog.selection(), items[3:])
            dialog.search.clear()
            dialog.same.setChecked(False)
            dialog.select_all()
            self.assertEqual(dialog.selection(), items[1:])
            dialog.close()
        with patch.object(Window, "valid", return_value=True):
            page.set_source(items[0])
            page.add_targets([*items, items[1]])
            self.assertEqual(page.selected, {2, 3, 4})
            page.rows[3][0].click()
            self.assertEqual(page.selected, {2, 4})
            page.set_source(items[3])
            self.assertEqual(page.selected, {2})
            page.clear_targets()
            self.assertFalse(page.toggle.isEnabled())

    def test_sync_task_pauses_releases_and_stops(self):
        w, rt = self.win, self.win.runtime
        ui = w.syncer
        w.show_page(w.pages.indexOf(ui))
        with (
            patch("fuchen_app.window_sync.mouse.Listener") as listener,
            patch("fuchen_app.window_sync.gui") as gui,
            patch.object(Window, "valid", return_value=True),
        ):
            gui.GetForegroundWindow.return_value = 10
            gui.WindowFromPoint.return_value = 10
            gui.GetAncestor.return_value = 10
            gui.ScreenToClient.return_value = (100, 200)
            gui.GetClientRect.return_value = (0, 0, 800, 600)
            gui.IsIconic.return_value = False
            ui.set_source(Window(10, 1, 2, "Test", "源窗口", "x.exe", (800, 600)))
            ui.add_targets([Window(11, 1, 2, "Test", "跟随", "x.exe", (800, 600))])
            ui.route.setCurrentIndex(1)
            ui.toggle.click()
            self.wait_for(lambda: listener.called)
            self.assertEqual(rt.state, State.SYNC)
            self.assertFalse(rt.begin_pick())
            self.assertFalse(rt.enable())
            self.assertFalse(w.scripts.schedule.isEnabled())
            self.assertFalse(ui.add.isEnabled())
            self.keys.bind.assert_any_call("暂停同步", "F8")
            self.keys.bind.assert_any_call("停止同步", "Esc")
            click = listener.call_args.kwargs["on_click"]
            click(200, 300, mouse.Button.left, True)
            self.wait_for(lambda: gui.PostMessage.call_count == 1)
            gui.GetForegroundWindow.return_value = 12
            self.wait_for(lambda: gui.PostMessage.call_count == 2)
            self.assertEqual(gui.PostMessage.call_args.args[1], 0x0202)
            gui.GetForegroundWindow.return_value = 10
            click(200, 300, mouse.Button.right, True)
            self.wait_for(lambda: gui.PostMessage.call_count == 3)
            rt._key("暂停同步")
            self.wait_for(lambda: gui.PostMessage.call_count == 4)
            self.assertTrue(rt.synchronizer.paused.is_set())
            ui.pause.click()
            click(200, 300, mouse.Button.right, True)
            self.wait_for(lambda: gui.PostMessage.call_count == 5)
            rt._key("停止同步")
            self.wait_for(lambda: rt.state == State.IDLE)
            self.assertEqual(gui.PostMessage.call_count, 6)
            self.assertIsNone(rt.synchronizer)
            self.assertTrue(w.scripts.schedule.isEnabled())

    def test_sync_conflicting_hotkey_and_shutdown(self):
        w = self.win
        ui = w.syncer
        with (
            patch("fuchen_app.window_sync.mouse.Listener") as listener,
            patch("fuchen_app.window_sync.gui") as gui,
            patch.object(Window, "valid", return_value=True),
        ):
            gui.GetForegroundWindow.return_value = 0
            ui.set_source(Window(10, 1, 2, "Test", "源", "x.exe", (800, 600)))
            ui.add_targets([Window(11, 1, 2, "Test", "目标", "x.exe", (800, 600))])
            self.keys.bind.side_effect = [None, ValueError("停止键占用"), None, None]
            ui.toggle.click()
            self.assertIsNone(w.runtime.synchronizer)
            self.assertEqual(w.runtime.state, State.IDLE)
            self.assertIn("停止键占用", w.toast.text.full)
            listener.assert_not_called()
            self.keys.bind.side_effect = None
            ui.toggle.click()
            self.wait_for(lambda: listener.called)
            worker = w.runtime.synchronizer
            w.close()
            self.assertFalse(worker.isRunning())
            self.assertIsNone(w.runtime.synchronizer)
            self.app.processEvents()
            gui.PostMessage.assert_not_called()

    def test_schedule_confirm_switch_and_cancel(self):
        w = self.win
        a, b = (save_unique(self.store.folder, PAYLOAD, name) for name in ("任务一", "任务二"))
        w.select_script(a)
        w.scripts.times.setValue(4)
        w.scripts.speed.setCurrentText("2.0×")
        w.scripts.stop.setCurrentText("End")
        dialog = ScheduleDialog(w, a, w.library.options(a))
        dialog.when.setDateTime(QDateTime.currentDateTime().addSecs(-5))
        self.assertFalse(dialog.validate())
        dialog.after(10)
        self.assertTrue(dialog.validate())
        with (
            patch.object(ScheduleDialog, "exec_", return_value=QDialog.Accepted),
            patch.object(StepsDialog, "exec_", return_value=QDialog.Rejected) as review,
        ):
            w.scripts.schedule.click()
            self.assertIsNone(w.scheduled)
            review.return_value = QDialog.Accepted
            w.scripts.schedule.click()
        self.assertTrue(w.schedule_timer.isActive())
        self.assertIsNone(w.runtime.job)
        w.scripts.times.setValue(1)
        w.select_script(b)
        plan = w.scheduled
        self.assertEqual(plan.script.path, a)
        self.assertEqual((plan.options.count, plan.options.speed, plan.options.stop), (4, 2.0, "End"))
        self.assertFalse(w.scripts.schedule.isEnabled())
        w.resize(960, 610)
        self.app.processEvents()
        self.assertGreater(w.schedule_status.width(), 180)
        w.schedule_status.click()
        self.assertIsNone(w.scheduled)
        self.assertFalse(w.schedule_timer.isActive())
        self.assertTrue(w.scripts.schedule.isEnabled())
        self.assertIsNone(w.runtime.job)

    def test_schedule_real_timer_executes_original_once(self):
        w = self.win
        first = save_unique(self.store.folder, PAYLOAD, "定时脚本")
        second = save_unique(self.store.folder, PAYLOAD, "另一个脚本")
        w.library.approve(Script.read(first))
        w.select_script(first)
        w.scripts.times.setValue(2)
        w.scripts.delay.setValue(1)
        deadline = int(time.time()) + 3
        with (
            patch("fuchen_app.script_workers.keyboard.Listener"),
            patch("fuchen_app.script_workers.keyboard.Controller"),
            patch("fuchen_app.script_workers.mouse.Controller"),
            patch("fuchen_app.script_workers.replay") as replay,
        ):
            calls = []
            replay.side_effect = lambda script, *_: calls.append((script.path, time.time()))
            w.play(first, at=deadline)
            w.select_script(second)
            self.assertIsNone(w.runtime.job)
            self.wait_for(lambda: w.scheduled is None and w.runtime.job is None, 5)
            w._schedule_tick()
        self.assertEqual([p for p, _ in calls], [first, first])
        self.assertGreaterEqual(calls[0][1], deadline)
        self.assertLess(calls[0][1] - deadline, 1)
        self.assertFalse(w.schedule_timer.isActive())

    def test_schedule_escape_during_preparation_does_not_rearm(self):
        w = self.win
        path = save_unique(self.store.folder, PAYLOAD)
        w.library.approve(Script.read(path))
        w.select_script(path)
        w.scripts.stop.setCurrentText("End")
        w.scripts.delay.setValue(30)
        with (
            patch("fuchen_app.script_workers.keyboard.Listener") as listener,
            patch("fuchen_app.script_workers.replay") as replay,
        ):
            w.play(path, at=int(time.time()) + 20)
            self.wait_for(lambda: listener.called)
            listener.call_args.kwargs["on_press"](keyboard.Key.esc)
            self.wait_for(lambda: w.runtime.job is None)
            self.assertFalse(w.schedule_timer.isActive())
            self.assertIsNone(w.scheduled)
            replay.assert_not_called()

    def test_schedule_rejects_changed_script_and_skips_conflicts(self):
        w = self.win
        path = save_unique(self.store.folder, PAYLOAD, "定时回放")
        w.library.approve(Script.read(path))
        w.select_script(path)
        w.play(path, at=int(time.time()) - 1)
        self.assertIsNone(w.scheduled)
        due = int(time.time()) + 600
        w.play(path, at=due)
        with patch("fuchen_app.main_window.time") as clock:
            clock.time.return_value = due + 30
            w._schedule_tick()
        self.assertIn("错过", w.toast.text.full)
        self.assertIsNone(w.scheduled)
        w.play(path, at=due)
        w.runtime.begin_device()
        with patch("fuchen_app.main_window.time") as clock:
            clock.time.return_value = due
            w._schedule_tick()
        self.assertIn("其他任务", w.toast.text.full)
        self.assertIsNone(w.scheduled)
        w.runtime.end_device()
        w.play(path, at=due)
        write_json(path, dict(PAYLOAD, records=PAYLOAD["records"] * 2), replace=True)
        with (
            patch("fuchen_app.main_window.time") as clock,
            patch("fuchen_app.script_workers.time") as worker_clock,
            patch("fuchen_app.script_workers.keyboard.Listener"),
            patch("fuchen_app.script_workers.replay") as replay,
        ):
            clock.time.return_value = worker_clock.time.return_value = due
            w._schedule_tick()
            self.wait_for(lambda: w.runtime.job is None)
            replay.assert_not_called()
        self.assertIn("内容已改变", w.toast.text.full)
        self.assertFalse(w.schedule_timer.isActive())

    def test_esc_during_countdown(self):
        with patch("fuchen_app.script_workers.keyboard.Listener") as listener:
            self.win.record()
            self.wait_for(lambda: listener.called)
            self.assertFalse(self.win.runtime.enable())
            listener.call_args.kwargs["on_press"](keyboard.Key.esc)
            self.wait_for(lambda: self.win.runtime.job is None)
        self.assertFalse(self.store.folder.exists())
        self.assertIn("已取消", self.win.toast.text.full)
        self.assertFalse(self.win.hud.isVisible())

    def test_record_then_replay_with_simulated_devices(self):
        self.store.prefs.countdown = 0
        with (
            patch("fuchen_app.script_workers.keyboard.Listener") as listener,
            patch("fuchen_app.script_workers.mouse.Listener") as mouse_listener,
        ):
            self.win.home.hero.record.click()
            self.wait_for(lambda: mouse_listener.called)
            listener.call_args.kwargs["on_press"](keyboard.Key.tab)
            listener.call_args.kwargs["on_release"](keyboard.Key.tab)
            listener.call_args.kwargs["on_press"](keyboard.Key.esc)
            self.wait_for(lambda: self.win.runtime.job is None)
        self.assertEqual(len(self.win.library.entries), 1)
        script = self.win.scripts.current
        self.assertEqual(len(Script.read(script).records), 2)
        self.win.scripts.delay.setValue(0)
        with (
            patch("fuchen_app.script_workers.keyboard.Listener"),
            patch("fuchen_app.script_workers.keyboard.Controller") as keys,
            patch("fuchen_app.script_workers.mouse.Controller"),
        ):
            self.win.home.recent_rows[0].play.click()
            self.wait_for(lambda: self.win.runtime.job is None)
            keys.return_value.press.assert_called_once_with(keyboard.Key.tab)
            keys.return_value.release.assert_called_once_with(keyboard.Key.tab)
        self.assertEqual(self.win.runtime.state, State.IDLE)
