"""在临时配置上覆盖首启确认和拒绝流程。"""

import tempfile
import unittest
from unittest.mock import patch

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog

from Fuchen import confirm_agreement, create_app, main
from fuchen_app.config_store import Store, write_json
from fuchen_app.views.information import AGREEMENT_VERSION, InformationDialog


class AgreementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or create_app(["Agreement tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(temp.name)

    def test_explicit_consent_and_cancel(self):
        dialog = InformationDialog("使用协议", first_run=True)
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(dialog.close)
        dialog.show()
        self.assertFalse(dialog.consent.isChecked())
        self.assertFalse(dialog.proceed.isEnabled())
        QTest.keyClick(dialog, Qt.Key_Return)
        self.assertTrue(dialog.isVisible())
        dialog.consent.click()
        self.assertTrue(dialog.proceed.isEnabled())
        dialog.decline.click()
        self.assertEqual(dialog.result(), QDialog.Rejected)
        dialog.show()
        dialog.proceed.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        dialog.show()
        dialog.close()
        self.assertEqual(dialog.result(), QDialog.Rejected)

    def test_reject_exits_before_main_window_or_hotkeys(self):
        with (
            patch("Fuchen.create_app") as app,
            patch("Fuchen.Store", return_value=self.store),
            patch.object(InformationDialog, "exec_", return_value=QDialog.Rejected),
            patch("Fuchen.MainWindow") as window,
        ):
            self.assertEqual(main(), 0)
            window.assert_not_called()
            app.return_value.exec_.assert_not_called()
        self.assertFalse(self.store.path.exists())

    def test_existing_config_and_changed_terms(self):
        write_json(self.store.path, {"version": 2, "click_key": "F3", "dark": True})
        with patch.object(InformationDialog, "exec_", return_value=QDialog.Accepted) as prompt:
            self.assertTrue(confirm_agreement(Store(self.store.root)))
            prefs = Store(self.store.root).prefs
            self.assertEqual(prefs.agreement_version, AGREEMENT_VERSION)
            self.assertEqual(prefs.click_key, "F3")
            self.assertTrue(prefs.dark)
            self.assertTrue(confirm_agreement(Store(self.store.root)))
            prompt.assert_called_once()
            with patch("Fuchen.AGREEMENT_VERSION", "next"):
                self.assertTrue(confirm_agreement(Store(self.store.root)))
            self.assertEqual(prompt.call_count, 2)

    def test_unsaved_confirmation_is_only_valid_for_this_session(self):
        with (
            patch.object(InformationDialog, "exec_", return_value=QDialog.Accepted),
            patch.object(self.store, "save", side_effect=PermissionError),
        ):
            self.assertTrue(confirm_agreement(self.store))
        self.assertIn("未能保存", self.store.warning)
        self.assertEqual(Store(self.store.root).prefs.agreement_version, "")

    def test_confirmation_does_not_overwrite_unreadable_settings(self):
        self.store.path.write_text("{", encoding="utf-8")
        store = Store(self.store.root)
        with patch.object(InformationDialog, "exec_", return_value=QDialog.Accepted):
            self.assertTrue(confirm_agreement(store))
        self.assertIn("暂未保存", store.warning)
        self.assertEqual(store.path.read_text(encoding="utf-8"), "{")
