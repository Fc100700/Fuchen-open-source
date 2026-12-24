import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from pynput import keyboard, mouse

from fuchen_app.config_store import ASSETS, Playback, Store, local_path, write_json
from fuchen_app.script_workers import Recorder, Task, replay
from fuchen_app.scripts import Library, Script, clean_name, position, save_unique
from fuchen_app.views.tools import FORMATS, convert_image

SCREEN = dict(left=-1280, top=0, width=3200, height=1080, coordinate_system="virtual_screen")
MOVE = dict(type="mouse", action="move", interval=20, details=dict(x=0, y=80, rx=0.4, ry=0.074074))
KEY = dict(type="keyboard", action="down", interval=0, details=dict(name="A", code=65))


def payload(*events):
    return {"meta": {"version": 2, "screen": SCREEN}, "records": list(events)}


class LocalDataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root)
        self.lib = Library(self.store)

    def test_only_version_two_preferences(self):
        write_json(self.root / "config.json", {"Sound": False})
        self.assertTrue(Store(self.root).prefs.sound)
        write_json(self.store.path, {"version": 1, "sound": False, "click_key": "F2"})
        self.assertEqual(Store(self.root).prefs, self.store.prefs)

    def test_bad_preferences(self):
        self.store.path.write_text("{", encoding="utf-8")
        store = Store(self.root)
        self.assertTrue(store.warning)
        self.assertEqual(store.prefs.click_key, "F8")
        write_json(
            store.path,
            dict(
                version=2,
                countdown=99,
                interval=-2,
                options={"a.json": 9},
                history={"../a.json": 1},
                play_key="F8",
            ),
            replace=True,
        )
        settings = Store(self.root).prefs
        self.assertEqual(
            (settings.countdown, settings.interval, settings.history, settings.play_key),
            (3, 0.1, {}, ""),
        )

    def test_local_path_only(self):
        with self.assertRaises(ValueError):
            local_path(r"\\invalid\share\example.json")
        for name in ("", "..", "x/y", r"x\y", "NUL", "con.txt", "a:b", "a."):
            with self.assertRaises(ValueError, msg=name):
                clean_name(name)

    def test_only_version_two_json_in_library(self):
        for name, data in (
            ("archive.txt", payload(MOVE)),
            ("list.json", [MOVE]),
            ("bad.json", {"records": [KEY]}),
            ("v1.json", {"meta": {"version": 1, "screen": SCREEN}, "records": [KEY]}),
            ("incomplete.json", {"meta": {"version": 2}, "records": [KEY]}),
        ):
            path = self.store.folder / name
            write_json(path, data)
            with self.assertRaises(ValueError):
                Script.read(path)
        good = save_unique(self.store.folder, payload(MOVE))
        self.assertEqual(Script.read(good).resolution, "3200 × 1080")
        self.assertEqual(Script.read(good).seconds, 0.02)
        self.lib.refresh()
        self.assertEqual([path for path, _ in self.lib.entries], [good])

    def test_corrupt_inputs(self):
        path = self.root / "bad.json"
        for raw in (
            [],
            {},
            {"records": []},
            ["x"],
            [dict(KEY, action="run")],
            [dict(MOVE, interval=-1)],
            [dict(MOVE, details={"x": 5})],
            [dict(MOVE, type="anything")],
            [dict(KEY, details=dict(code=999))],
        ):
            write_json(path, payload(*raw) if isinstance(raw, list) else raw, replace=True)
            with self.assertRaises(ValueError):
                Script.read(path)

    def test_empty_recording_and_collision(self):
        with self.assertRaises(ValueError):
            save_unique(self.store.folder, {"records": []})
        self.assertFalse(self.store.folder.exists())
        first = save_unique(self.store.folder, payload(KEY))
        second = save_unique(self.store.folder, payload(MOVE))
        self.assertNotEqual(first, second)
        self.assertTrue(first.name.endswith("-01.json"))
        with self.assertRaises(FileExistsError):
            self.lib.rename(second, first.stem)
        self.assertEqual(Script.read(first).records, [KEY])
        self.assertEqual(Script.read(second).records, [MOVE])

    def test_write_error_preserves_file(self):
        initial = save_unique(self.root, payload(MOVE))
        with patch("os.fsync", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                write_json(initial, {}, replace=True)
        self.assertEqual(Script.read(initial).records, [MOVE])
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_change_requires_new_review_and_rename_transfers_settings(self):
        path = save_unique(self.store.folder, payload(KEY))
        self.store.prefs.options[path.name] = dict(count=5, speed=1.5)
        self.lib.approve(Script.read(path))
        new = self.lib.rename(path, "自定义")
        self.store.save()
        lib = Library(Store(self.root))
        self.assertEqual(lib.options(new), Playback(count=5, speed=1.5))
        self.assertFalse(lib.needs_review(Script.read(new)))
        write_json(new, payload(MOVE), replace=True)
        self.assertTrue(lib.needs_review(Script.read(new)))

    def test_virtual_screen_coordinates(self):
        info = dict(x=-400, y=100, rx=0.275, ry=0.092593)
        self.assertEqual(position(info, SCREEN, SCREEN), (-400, 100))
        target = dict(left=0, top=0, width=1600, height=540)
        self.assertEqual(position(info, SCREEN, target), (440, 50))
        self.assertEqual(position(dict(x=-30, y=600, rx=-0.1, ry=1.1), SCREEN, target), (0, 539))

    def test_recording_and_stop_key(self):
        job = Task("录制")
        job.recorder = Recorder(SCREEN)
        job._pressed(keyboard.Key.ctrl)
        job._released(keyboard.Key.ctrl)
        job.recorder.click(320, 540, mouse.Button.left, True)
        job.recorder.scroll(320, 540, 0, 1)
        job._pressed(keyboard.Key.esc)
        job._released(keyboard.Key.esc)
        self.assertTrue(job.stop.is_set())
        script = Script.read(save_unique(self.root, job.recorder.payload))
        self.assertEqual(len(script.records), 4)
        self.assertEqual(script.records[2]["details"]["rx"], 0.5)

    def test_cancelled_playback_releases_buttons(self):
        click = dict(
            type="mouse",
            action="down",
            interval=1,
            details=dict(button="right", x=1, y=1, rx=0.4, ry=0.001),
        )
        script = Script(self.root / "example.json", [KEY, click, MOVE], SCREEN, "")
        stop, keys, pointer = Mock(), Mock(), Mock()
        stop.wait.side_effect = [False, False, True]
        replay(script, 2.0, stop, SCREEN, keys, pointer)
        stop.wait.assert_called_with(0.01)
        keys.release.assert_called_once_with(keys.press.call_args.args[0])
        pointer.release.assert_called_once_with(mouse.Button.right)
        self.assertEqual(pointer.position, (1, 1))

    def test_image_formats_and_no_overwrite(self):
        for fmt in FORMATS:
            path = convert_image(ASSETS / "fc.png", self.root, fmt)
            self.assertGreater(path.stat().st_size, 100)
            if fmt == "PDF":
                self.assertTrue(path.read_bytes().startswith(b"%PDF"))
            else:
                with Image.open(path) as check:
                    self.assertEqual(check.size, (100, 100))
        another = convert_image(ASSETS / "fc.png", self.root, "PNG")
        self.assertEqual(another.name, "fc (2).png")
