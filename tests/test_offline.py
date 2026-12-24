"""从空 Python 进程启动整套客户端并拦截网络和外部程序调用。"""

import ast
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OfflineTests(unittest.TestCase):
    def test_only_local_imports(self):
        forbidden = {
            "aiohttp",
            "requests",
            "httpx",
            "http",
            "socket",
            "ssl",
            "webbrowser",
            "selenium",
            "urllib",
            "subprocess",
            "QtNetwork",
            "QtWebEngine",
            "ftplib",
        }
        for path in [*ROOT.glob("*.py"), *(ROOT / "fuchen_app").rglob("*.py")]:
            source = path.read_text(encoding="utf8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    modules = [alias.name for alias in node.names]
                    if isinstance(node, ast.ImportFrom) and node.module:
                        modules.append(node.module)
                    for module in modules:
                        self.assertFalse(forbidden.intersection(module.split(".")), (path, module))
            self.assertNotIn("http://", source)
            self.assertNotIn("https://", source)

    def test_no_network_or_launch_during_gui_and_local_actions(self):
        code = textwrap.dedent("""
            import sys
            attempts = []
            def audit(event, args):
                if event.startswith(('socket.', 'urllib.', 'http.client.', 'webbrowser.',
                                     'subprocess.', 'os.system', 'os.startfile')):
                    attempts.append(event)
                    raise RuntimeError('Unexpected external call')
            sys.addaudithook(audit)

            from Fuchen import create_app, MainWindow, Qt
            from tempfile import TemporaryDirectory
            from pathlib import Path
            from fuchen_app.config_store import ASSETS, Store
            from fuchen_app.views.information import DOCUMENTS, InformationDialog
            from fuchen_app.views.tools import convert_image
            from fuchen_app.scripts import save_unique, Script
            from fuchen_app.script_workers import Recorder, replay, virtual_screen
            import threading

            class Device:
                pass

            app = create_app(['offline-check'])
            with TemporaryDirectory() as folder:
                data = Store(Path(folder))
                for title in DOCUMENTS:
                    dialog = InformationDialog(title)
                    dialog.setAttribute(Qt.WA_DontShowOnScreen)
                    dialog.show()
                    dialog.grab()
                    dialog.close()
                win = MainWindow(data)
                win.setAttribute(Qt.WA_DontShowOnScreen)
                win.show()
                app.processEvents()
                win.click_test.setAttribute(Qt.WA_DontShowOnScreen)
                win.home.speed_test.click()
                win.click_test.target.click()
                win.click_test.target.click()
                win.click_test.close()
                win.settings.check_update.click()
                rec = Recorder(virtual_screen())
                rec.append('mouse', 'move', rec.coords(1, 2))
                path = save_unique(data.folder, rec.payload)
                for i in range(win.pages.count()):
                    win.show_page(i)
                    app.processEvents()
                    win.grab()
                replay(Script.read(path), 1, threading.Event(), rec.screen, Device(), Device())
                convert_image(ASSETS / 'fc.png', Path(folder), 'PNG')
                data.save()
                assert win.runtime.job is None
                win.close()
                app.processEvents()
            if attempts:
                raise AssertionError(attempts)
        """)
        result = subprocess.run(
            [sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, timeout=35
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
