"""No real serial ports, keyboard hooks, HID devices or flash writes."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from pynput import mouse
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from Fuchen import MainWindow, create_app
from fuchen_app import flasher
from fuchen_app.config_store import Playback, Settings, Store
from fuchen_app.device import (
    BUTTONS,
    DOWN,
    EVENT,
    MEDIA,
    POINTER,
    UP,
    V3,
    WHEEL,
    Board,
    axis,
    compile_events,
)
from fuchen_app.hid_keys import KEYBOARD, USAGE, conflicts
from fuchen_app.ports import Port
from fuchen_app.runtime import Runtime, State
from fuchen_app.script_workers import Recorder, Task, output_area
from fuchen_app.script_workers import test_mapping as probe_mapping
from fuchen_app.scripts import Script, save_unique

SCREEN = dict(left=0, top=0, width=1920, height=1080, coordinate_system="virtual_screen")
MULTI = dict(SCREEN, left=-1920, width=3840)
NEW = Port("COM15", 0x303A, 0x4005, "test", "", "")
ROM = Port("COM21", 0x303A, 0x1001, "test", "", "")


def key(vk, action="down", delay=1):
    return dict(type="keyboard", action=action, interval=delay, details={"name": "VK", "code": vk})


def script(*events, screen=SCREEN):
    return Script(Path("sample.json"), list(events), screen, "")


class FakePort:
    port = "COM15"
    in_waiting = 0

    def __init__(self):
        self.commands = []
        self.responses = {}
        self.closed = False

    def write(self, packet):
        cmd = packet.decode().strip()
        self.commands.append(cmd)
        if cmd.startswith("BEGIN "):
            self.total = int(cmd.split()[1])
        self.reply = self.responses.get(cmd, "OK")
        if cmd == "PING":
            self.reply = self.responses.get(cmd, V3)
        elif cmd.startswith("BEGIN "):
            self.reply = "READY 2048"
        elif cmd.startswith("BLOCK "):
            self.reply = f"OK {int(cmd.split()[1]) + len(cmd.split()[3]) // 20}"
        elif cmd == "STATUS":
            self.reply = f"DONE {self.total}"
        return len(packet)

    def read_until(self, *_):
        return (self.reply + "\n").encode() if self.reply else b""

    def reset_input_buffer(self):
        pass

    def close(self):
        self.closed = True


def connected():
    board = Board()
    board.port = FakePort()
    board.version, board.keyboard = V3, True
    return board


class ProtocolTests(unittest.TestCase):
    def test_keyboard_range_and_conflicts(self):
        self.assertEqual(KEYBOARD.keys(), USAGE.keys())
        self.assertEqual([USAGE[k] for k in (0x70, 0x7B, 0x7C, 0x87)], [58, 69, 104, 115])
        self.assertEqual(
            [USAGE[k] for k in (0xA2, 0xA3, 0x5C, 0x60, 0xBA)], [224, 228, 231, 98, 51]
        )
        self.assertTrue(conflicts([17], [0xA3]))
        self.assertFalse(conflicts([17], [65]))
        self.assertFalse(Playback.parse(dict(hardware="yes")).hardware)
        self.assertFalse(Settings.parse(dict(version=2, target=[None])).target)

    def test_consumer_control_report(self):
        src = script(key(0xAF), key(0xAF, "up"))
        data = list(EVENT.iter_unpack(compile_events(src, Playback(), SCREEN)))
        self.assertEqual([e[1:3] for e in data], [(MEDIA, 0xE9), (MEDIA, 0)])
        with self.assertRaisesRegex(ValueError, "媒体键"):
            compile_events(script(key(0xAF), key(0xB0)), Playback(), SCREEN)

    def test_timing_and_shortcuts(self):
        source = script(key(0xA2), key(67), key(67, "up"), key(0xA2, "up"))
        data = list(EVENT.iter_unpack(compile_events(source, Playback(speed=4.0), SCREEN)))
        self.assertEqual(sum(e[0] for e in data), 1)
        self.assertEqual([e[1:3] for e in data], [(DOWN, 224), (DOWN, 6), (UP, 6), (UP, 224)])

    def test_scroll_as_first_action_keeps_pointer_position(self):
        rec = Recorder(SCREEN)
        rec.scroll(430, 330, 0, 1)
        rec.scroll(430, 330, 0, 2)
        packets = list(EVENT.iter_unpack(compile_events(script(*rec.records), Playback(), SCREEN)))
        self.assertEqual([e[1] for e in packets], [POINTER, WHEEL, WHEEL])
        self.assertEqual(packets[0][3:], (axis(430, 1920), axis(330, 1080)))

    def test_drag_wheel_and_side_buttons(self):
        rec = Recorder(SCREEN)
        rec.click(0, 0, mouse.Button.x1, True)
        rec.append("mouse", "move", rec.coords(143, 22))
        rec.click(1919, 1079, mouse.Button.x1, False)
        rec.scroll(1919, 1079, -400, 128)
        data = list(EVENT.iter_unpack(compile_events(script(*rec.records), Playback(), SCREEN)))
        self.assertEqual([e[1:3] for e in data[:3]], [(POINTER, 8), (POINTER, 8), (POINTER, 0)])
        self.assertEqual(data[2][3:], (axis(1919, 1920), axis(1079, 1080)))
        self.assertTrue(all(e[1] == WHEEL for e in data[3:]))
        self.assertEqual(tuple(sum(e[i] for e in data[3:]) for i in (3, 4)), (-400, 128))
        self.assertTrue(all(0 <= e < 32768 for e in data[2][3:]))

    def test_multi_screen_requires_successful_probe(self):
        board = connected()
        rec = Recorder(MULTI)
        rec.click(-24, 20, mouse.Button.left, True)
        source = script(*rec.records, screen=MULTI)
        with (
            patch("fuchen_app.script_workers.primary_screen", return_value=SCREEN),
            patch("fuchen_app.script_workers.virtual_screen", return_value=MULTI),
            patch("fuchen_app.script_workers.time.sleep"),
            patch("win32api.GetCursorPos", side_effect=[(480, 675), (1440, 405)]),
        ):
            with self.assertRaisesRegex(ValueError, "多屏"):
                output_area(board, source, MULTI)
            self.assertIn("主屏", probe_mapping(board))
            with self.assertRaisesRegex(ValueError, "超出"):
                compile_events(source, Playback(), MULTI, output_area(board, source, MULTI))
        self.assertEqual(len(board.port.commands), 3)
        self.assertEqual(board.port.commands[-1], "STOP")

    def test_preflight_before_output(self):
        for src, msg in [
            (script(key(65), key(27)), "第 2 步"),
            (script(key(255)), "VK 255"),
            (script(*[key(i) for i in range(65, 72)]), "6 个"),
        ]:
            with self.assertRaisesRegex(ValueError, msg):
                compile_events(src, Playback(), SCREEN)
        board = connected()
        task = Task(
            "回放", options=Playback(hardware=True, delay=0), script=script(key(27)), board=board
        )
        with patch("fuchen_app.script_workers.keyboard.Listener"):
            task.run()
        self.assertIn("停止键", task.error)
        self.assertEqual(board.port.commands, ["PING"])

    def test_current_location_click_and_keyboard(self):
        board = connected()
        for vk in (1, 5, 0x70):
            board.key(vk, True)
        for vk in (0x70, 5, 1):
            board.key(vk, False)
        data = [EVENT.unpack(bytes.fromhex(cmd[4:])) for cmd in board.port.commands]
        self.assertEqual(
            [e[1:3] for e in data],
            [(BUTTONS, 1), (BUTTONS, 9), (DOWN, 58), (UP, 58), (BUTTONS, 1), (BUTTONS, 0)],
        )

    def test_cancel_before_start_and_timeout(self):
        stop = threading.Event()
        board = connected()
        stop.set()
        board.play(EVENT.pack(100, DOWN, 5, 0, 0), stop, lambda: True)
        self.assertEqual(board.port.commands, ["BEGIN 1", "STOP"])
        fake = board.port
        fake.responses["PING"] = ""
        with self.assertRaisesRegex(RuntimeError, "超时"):
            board.ping()
        self.assertTrue(fake.closed)
        self.assertFalse(board.name)

    def test_old_mouse_only_and_unrelated_port(self):
        board = Board()
        fake = FakePort()
        fake.responses.update({"PING": "PONG S3HID 2", "UP ?": "ERR COMMAND"})
        with patch("serial.Serial", return_value=fake), patch("time.sleep"):
            board.connect("COM15")
            self.assertFalse(board.keyboard)
            board.validate_target([1])
            with self.assertRaises(ValueError):
                board.validate_target([65])
            board.key(1, True)
            self.assertIn("MDOWN left", fake.commands)
            board.close()
            fake.responses["PING"] = "OTHER DEVICE"
            with self.assertRaises(RuntimeError):
                board.connect("COM15")
            self.assertEqual(fake.commands[-1], "PING")

    def test_firmware_hashes_and_runtime_port_block(self):
        images = flasher.load_images()
        self.assertEqual([address for address, _ in images], [0, 0x8000, 0xE000, 0x10000])
        self.assertIn(b"PONG FUCHEN 3", images[-1][1])
        self.assertNotIn(b"Logitech", images[-1][1])
        with tempfile.TemporaryDirectory() as tmp:
            for image, (_, data) in zip(flasher.IMAGES, images):
                (Path(tmp) / image.name).write_bytes(data)
            (Path(tmp) / flasher.IMAGES[-1].name).write_bytes(b"bad")
            with self.assertRaises(flasher.CheckError):
                flasher.load_images(Path(tmp))
        with patch.object(flasher.esptool, "connect_esp") as connect:
            with self.assertRaises(flasher.CheckError):
                flasher.operate(NEW, 921600, True, None, Mock(), Mock())
            connect.assert_not_called()

    def test_both_esp32s3_images_and_flash_stub(self):
        images = flasher.load_images()
        for index in (0, 3):
            image = flasher.esptool.bin_image.LoadFirmwareImage("esp32s3", images[index][1])
            self.assertEqual(image.chip_id, 9)
            self.assertEqual(image.stored_digest, image.calc_digest)
        chip = object.__new__(flasher.esptool.CHIP_DEFS["esp32s3"])
        stub = flasher.esptool.StubFlasher(chip)
        self.assertTrue(stub.text and stub.entry)

    def test_flasher_backup_failure_and_verified_write(self):
        rom = MagicMock(CHIP_NAME="ESP32-S3", secure_download_mode=False)
        rom.get_secure_boot_enabled.return_value = False
        rom.get_flash_encryption_enabled.return_value = False
        rom.read_mac.return_value = bytes(range(6))
        tool = MagicMock(__version__="5.7.0")
        tool.connect_esp.return_value.__enter__.return_value = rom
        tool.detect_flash_size.return_value = "16MB"
        tool.flash_size_bytes.return_value = 16 * 1024 * 1024
        tool.read_flash.return_value = b"truncated"
        with (
            patch.object(flasher, "esptool", tool),
            patch.object(flasher, "scan_ports", return_value=[ROM]),
        ):
            with self.assertRaises(flasher.CheckError):
                flasher.operate(ROM, 115200, True, Path("unused"), Mock(), Mock())
            tool.write_flash.assert_not_called()
            flasher.operate(ROM, 921600, True, None, Mock(), Mock())
            tool.write_flash.assert_called_once()
            tool.verify_flash.assert_called_once()
            self.assertEqual(
                tool.verify_flash.call_args.args[1], tool.write_flash.call_args.args[1]
            )


class DeviceWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or create_app(["Device tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)
        self.store.prefs.sound = False
        self.rt = Runtime(self.store.prefs, keys_factory=Mock())
        self.win = MainWindow(self.store, self.rt)
        self.win.setAttribute(Qt.WA_DontShowOnScreen)
        self.win.hud.setAttribute(Qt.WA_DontShowOnScreen)
        scan = patch("fuchen_app.views.devices.scan_ports", return_value=[NEW, ROM])
        scan.start()
        self.addCleanup(scan.stop)
        self.win.show()
        self.app.processEvents()

    def tearDown(self):
        self.win.quitting = True
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def wait(self, predicate):
        for _ in range(200):
            if predicate():
                return
            QTest.qWait(10)
        self.fail("task did not finish")

    def connect(self):
        fake = FakePort()
        with patch("serial.Serial", return_value=fake):
            self.win.device_status.click()
            self.win.devices.connect_btn.click()
            self.assertEqual(self.rt.state, State.DEVICE)
            self.assertFalse(self.rt.enable())
            self.wait(lambda: self.rt.state == State.IDLE)
        self.assertTrue(self.rt.board.modern)
        self.assertEqual(Store(self.store.root).prefs.last_port, "COM15")
        return fake

    def test_device_flow_and_flash_cancel(self):
        fake = self.connect()
        ui = self.win.devices
        ui.tabs.button(1).click()
        self.assertEqual(ui.download.currentData(), ROM)
        with (
            patch.object(QMessageBox, "warning", return_value=QMessageBox.No),
            patch.object(flasher, "operate") as run,
        ):
            ui.burn.click()
            run.assert_not_called()
        self.assertFalse(fake.closed)
        ui.tabs.button(0).click()
        ui.connect_btn.click()
        self.wait(lambda: self.rt.state == State.IDLE)
        self.assertTrue(fake.closed)

    def test_flash_worker_releases_link_and_locks_tasks(self):
        port = self.connect()
        page = self.win.devices
        page.tabs.button(1).click()

        def flash(selected, baud, write, backup, info, progress):
            self.assertEqual(selected, ROM)
            self.assertTrue(port.closed and write)
            self.assertEqual(self.rt.state, State.DEVICE)
            progress(65, "写入")
            return "测试通过"

        with (
            patch.object(QMessageBox, "warning", return_value=QMessageBox.Yes),
            patch.object(flasher, "operate", side_effect=flash),
        ):
            page.burn.click()
            self.assertFalse(self.rt.start(Task("录制")))
            self.win.close()
            self.assertTrue(self.win.isVisible())
            self.wait(lambda: self.rt.state == State.IDLE)
        self.assertEqual(page.progress.value(), 100)
        self.assertFalse(self.rt.board.name)
        self.assertTrue(self.win.home.hero.record.isEnabled())

    def test_recent_script_hardware_only(self):
        src = script(key(65), key(65, "up"))
        path = save_unique(self.store.folder, src.payload())
        self.win.library.approve(Script.read(path))
        self.win.select_script(path)
        self.win.scripts.output.setCurrentIndex(1)
        self.win.scripts.delay.setValue(0)
        self.win.scripts.times.setValue(2)
        self.assertTrue(Store(self.store.root).prefs.options[path.name]["hardware"])
        self.win.home.recent_rows[0].play.click()
        self.assertIsNone(self.rt.job)
        self.assertIn("Fuchen HID 3", self.win.toast.text.full)
        fake = self.connect()
        with (
            patch("fuchen_app.script_workers.keyboard.Listener"),
            patch("fuchen_app.script_workers.keyboard.Controller") as keys,
            patch("fuchen_app.script_workers.mouse.Controller") as pointer,
        ):
            self.win.home.recent_rows[0].play.click()
            self.wait(lambda: self.rt.job is None)
            keys.assert_not_called()
            pointer.assert_not_called()
        self.assertEqual(fake.commands.count("START"), 2)
        self.assertEqual(fake.commands[-1], "STOP")

    def test_scheduled_hardware_rechecks_connection_and_never_falls_back(self):
        port = self.connect()
        path = save_unique(self.store.folder, script(key(65), key(65, "up")).payload())
        self.win.library.approve(Script.read(path))
        self.win.select_script(path)
        self.win.scripts.output.setCurrentIndex(1)
        due = int(time.time()) + 600
        self.win.play(path, at=due)
        self.win.scripts.output.setCurrentIndex(0)
        with (
            patch("fuchen_app.main_window.time") as clock,
            patch("fuchen_app.script_workers.time") as worker_clock,
            patch("fuchen_app.script_workers.keyboard.Listener"),
            patch("fuchen_app.script_workers.keyboard.Controller") as keys,
            patch("fuchen_app.script_workers.mouse.Controller") as pointer,
        ):
            clock.time.return_value = worker_clock.time.return_value = due
            self.win._schedule_tick()
            self.wait(lambda: self.rt.job is None)
            self.assertEqual(port.commands.count("START"), 1)
            self.win.scripts.output.setCurrentIndex(1)
            self.win.play(path, at=due + 600)
            self.rt.board.close()
            clock.time.return_value = worker_clock.time.return_value = due + 600
            self.win._schedule_tick()
            self.assertIsNone(self.rt.job)
            self.assertIn("未连接", self.win.toast.text.full)
            keys.assert_not_called()
            pointer.assert_not_called()

    def test_switch_and_hold_repeat(self):
        fake = self.connect()
        self.win.show_page(0)
        ui = self.win.home
        ui.output.setCurrentIndex(1)
        ui.mode.setCurrentIndex(1)
        self.app.processEvents()
        self.assertGreater(ui.trigger.width(), 100)
        self.store.prefs.trigger = [65]
        self.store.prefs.target = [65]
        self.assertFalse(self.rt.enable())
        self.store.prefs.target = [0x70]
        self.store.prefs.trigger = [0x91]
        held = threading.Event()
        with patch(
            "fuchen_app.repeat.win32api.GetAsyncKeyState",
            side_effect=lambda vk: 0x8000 if held.is_set() and vk == 0x91 else 0,
        ):
            ui.toggle.click()
            QTest.qWait(40)
            held.set()
            self.wait(lambda: self.rt.state == State.CLICKING)
            held.clear()
            self.wait(lambda: self.rt.state == State.ARMED)
            ui.toggle.click()
            self.wait(lambda: self.rt.state == State.IDLE)
            self.assertIn("NOW " + EVENT.pack(0, DOWN, 58, 0, 0).hex(), fake.commands)
            self.assertEqual(fake.commands[-1], "STOP")
            ui.mode.setCurrentIndex(0)
            ui.toggle.click()
            self.rt._key("连点")
            self.wait(lambda: fake.commands.count("NOW " + EVENT.pack(0, DOWN, 58, 0, 0).hex()) > 1)
            ui.toggle.click()
            self.wait(lambda: self.rt.state == State.IDLE)
