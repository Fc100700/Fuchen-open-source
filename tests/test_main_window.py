"""临时目录 + 隐藏的 Qt 窗口。替身接管全局按键和输入设备。"""

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PyQt5.QtCore import QEvent, QFile, QObject, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QLabel, QPushButton, QSpinBox
from pynput import keyboard

from Fuchen import create_app, MainWindow
from fuchen_app import VERSION
from fuchen_app.config_store import Store, write_json
from fuchen_app.runtime import Runtime, State
from fuchen_app.script_workers import Task
from fuchen_app.scripts import Script, save_unique
from fuchen_app.views.information import DOCUMENTS, InformationDialog
from fuchen_app.views.library import StepsDialog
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

    def test_qq_send_is_a_notice_only(self):
        w = self.win
        w.show_page(1)
        before = w.pages.currentWidget()
        w.sidebar.qq_send.click()
        self.assertEqual(w.pages.count(), 5)
        self.assertIs(w.pages.widget(2), w.devices)
        self.assertEqual(w.toast.text.full, "功能正在开发")
        self.assertIs(w.pages.currentWidget(), before)
        self.assertTrue(w.sidebar.nav[1].isChecked())
        self.assertEqual(w.runtime.state, State.IDLE)

    def test_version_documents_and_unbound_update(self):
        w = self.win
        w.resize(960, 610)
        w.show_page(4)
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
            w.show_page(3)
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
        for page, spin in ((0, w.home.interval), (4, w.settings.delay)):
            w.show_page(page)
            self.app.processEvents()
            initial = spin.value()
            QTest.mouseClick(spin, Qt.LeftButton, pos=QPoint(spin.width() - 13, 9))
            self.assertAlmostEqual(spin.value(), initial + spin.singleStep())
            QTest.mouseClick(spin, Qt.LeftButton, pos=QPoint(spin.width() - 13, 27))
            self.assertAlmostEqual(spin.value(), initial)

    def test_picker_tracks_cursor_without_job_and_exits_on_right_click(self):
        w = self.win
        w.show_page(3)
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
        w.show_page(3)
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
