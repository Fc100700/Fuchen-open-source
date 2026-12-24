"""Fuchen 的本地桌面入口。"""

import os
import sys

from PyQt5.QtCore import QCoreApplication, Qt, QTranslator
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication, QDialog

from fuchen_app import VERSION
from fuchen_app.config_store import ASSETS, Store
from fuchen_app.main_window import MainWindow
from fuchen_app.views.icons import icon
from fuchen_app.views.information import AGREEMENT_VERSION, InformationDialog
from fuchen_app.views.widgets import stylesheet


def create_app(argv):
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    os.environ.setdefault("QT_QPA_PLATFORM", "windows:fontengine=freetype")
    app = QApplication(argv)
    app.setApplicationName("Fuchen")
    app.setApplicationVersion(VERSION)
    app.translation = QTranslator(app)
    app.translation.load(str(ASSETS / "qt_zh_CN.qm"))
    app.installTranslator(app.translation)
    return app


def confirm_agreement(store):
    if store.prefs.agreement_version == AGREEMENT_VERSION:
        return True
    QApplication.instance().setStyleSheet(stylesheet(store.prefs.dark))
    dialog = InformationDialog("使用协议", first_run=True)
    if dialog.exec_() != QDialog.Accepted:
        return False
    store.prefs.agreement_version = AGREEMENT_VERSION
    if store.warning:
        # 读取配置出错时，不能因确认协议而用默认值覆盖原文件。
        store.warning += " 本次协议确认暂未保存。"
        return True
    try:
        store.save()
    except (OSError, ValueError):
        store.warning = "未能保存使用协议确认记录，下次启动时可能需要重新确认。"
    return True


def main():
    app = create_app(sys.argv)
    app.setWindowIcon(icon("logo", "", 48))
    store = Store()
    if not confirm_agreement(store):
        return 0
    window = MainWindow(store)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
