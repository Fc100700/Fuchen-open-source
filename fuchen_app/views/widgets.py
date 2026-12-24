"""Fuchen 界面公用控件和主题。"""

from string import Template

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
)

from . import arrows_rc  # noqa: F401  注册 :/icons 下的两枚箭头
from .icons import icon, pixmap

LIGHT = dict(
    bg="#f6f8fe",
    side="#edf3fd",
    line="#dbe3f2",
    edge="#c5cfe1",
    card="#ffffff",
    ink="#10172e",
    sub="#566078",
    icon="#424d64",
    accent="#1659f8",
    primary="#1555f6",
    hover="#1046d8",
    tint="#e7efff",
    soft="#f0f4fd",
    active="#d5e4ff",
    disabled="#8895ae",
)
DARK = dict(
    bg="#161d30",
    side="#1a243b",
    line="#33415d",
    edge="#465571",
    card="#202c45",
    ink="#f0f4ff",
    sub="#bdc9e2",
    icon="#c7d4ee",
    accent="#88baff",
    primary="#235bea",
    hover="#3972ff",
    tint="#2a4168",
    soft="#263652",
    active="#304d7d",
    disabled="#7f91b1",
)


def _theme_colors(dark):
    # 窗口内提示使用另一套主题的前景和底色，与当前页面形成对比。
    base, notice = (DARK, LIGHT) if dark else (LIGHT, DARK)
    return dict(
        base,
        notice_bg=notice["card"],
        notice_ink=notice["ink"],
        notice_accent=notice["accent"],
        notice_hover=notice["tint"],
    )


colors = _theme_colors(False)


SPIN_STYLE = """
QSpinBox, QDoubleSpinBox {
    border: 1px solid #E5E6EB;
    border-radius: 6px;
    background: #FFFFFF;
    min-height: 34px;
    padding: 0 10px;
    padding-right: 28px;
}
QSpinBox:focus, QDoubleSpinBox:focus { border-color: #3370FF; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    width: 26px;
    height: 17px;
    background: transparent;
    border: none;
    border-left: 1px solid #EDEFF2;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-position: top right;
    border-bottom: 1px solid #EDEFF2;
}
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: #F5F6F8; }
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed,
QDoubleSpinBox::up-button:pressed, QDoubleSpinBox::down-button:pressed { background: #E9EBEE; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url(:/icons/arrow-up.svg); width: 9px; height: 9px;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url(:/icons/arrow-down.svg); width: 9px; height: 9px;
}
"""

DARK_SPIN_STYLE = """
QSpinBox, QDoubleSpinBox { background: $card; border-color: $edge; }
QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { border-color: $edge; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: $tint; }
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed,
QDoubleSpinBox::up-button:pressed, QDoubleSpinBox::down-button:pressed { background: $active; }
"""


def stylesheet(dark):
    colors.update(_theme_colors(dark))
    spin_style = SPIN_STYLE + (Template(DARK_SPIN_STYLE).substitute(colors) if dark else "")
    return Template("""
QWidget { font-family: "Microsoft YaHei UI"; font-size: 16px; color: $ink; }
QWidget#window, QDialog, QMessageBox { background: $bg; }
QWidget#window { border: 1px solid $line; }
QFrame#sidebar { background: $side; border-right: 1px solid $line; }
QFrame#card { background: $card; border: 1px solid $line; border-radius: 15px; }
QFrame#soft, QLabel#badge { background: $soft; border-radius: 10px; }
QFrame#divider { background-color: $line; border: none; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 32px; font-weight: bold; }
QLabel#brand, QLabel#version { font: bold 23px 'Segoe UI'; }
QLabel#buildVersion { font: bold 15px 'Segoe UI'; color: $accent; }
QLabel#version, QLabel#blue, QLabel#badge, QLabel#selected { color: $accent; }
QLabel#section { font-size: 22px; font-weight: bold; }
QLabel#subheading { font-size: 19px; font-weight: bold; }
QLabel#caption, QLabel#tiny, QLabel#muted { color: $sub; }
QLabel#caption { font-size: 15px; }
QLabel#tiny { font-size: 14px; }
QLabel#bold, QLabel#selected, QLabel#badge { font-weight: bold; }
QLabel#metric { font: bold 20px 'Segoe UI'; }
QLabel#score { font: bold 30px 'Segoe UI'; color: $accent; }
QLabel#badge { padding: 2px 10px; }
QLabel#heroTitle { font-size: 35px; color: #101931; font-weight: bold; }
QLabel#heroSub { font-size: 16px; color: #475677; }
QLabel#number { border-radius: 16px; background: $tint; color: $accent; font: bold 17px 'Segoe UI'; }
QLabel#tile { border-radius: 9px; background: $tint; }
QFrame#row, QFrame#selectedRow { border-radius: 10px; }
QFrame#row:hover { background: $soft; }
QFrame#selectedRow { background: $tint; }
QPushButton, QComboBox, QAbstractSpinBox, QLineEdit {
    border: 1px solid $edge; border-radius: 8px; background: $card; padding: 0 11px;
    selection-background-color: $primary; selection-color: white;
}

QPushButton { font-weight: normal; }
QPushButton#left, QPushButton#middle, QPushButton#right { font-size: 17px; }
QComboBox[hotkey="true"] { font-size: 17px; }
QPushButton:hover, QComboBox:hover { border-color: $accent; background: $soft; color: $accent; }
QComboBox:focus, QAbstractSpinBox:focus, QLineEdit:focus { border: 1px solid $accent; }
QPushButton:pressed { background: $active; }
QPushButton#primary { color: white; background-color: $primary; border: none; font-weight: bold; }
QPushButton#primary:hover { background: $hover; }
QPushButton#primary:pressed { background: #1239ad; }
QPushButton#primary[large="true"] { font-size: 19px; }
QPushButton#plain, QPushButton#link, QPushButton#nav, QPushButton#caption, QPushButton#close,
QPushButton#tool, QPushButton#quiet {
    background: transparent; border: none; padding: 0; 
}
QPushButton#nav { text-align: left; padding-left: 15px; font-size: 18px; }
QPushButton#nav[small="true"] { font-size: 16px; }
QPushButton#plain:hover, QPushButton#nav:hover, QPushButton#tool:hover,
QPushButton#caption:hover, QPushButton#caption:checked { background: $tint; }
QPushButton#nav:checked { background: $active; color: $accent; font-weight: bold; }
QPushButton#caption, QPushButton#close { border-radius: 0; }
QPushButton#close:hover { background: #ffc5ca; }
QPushButton#tool { background: $tint; }
QPushButton#link { color: $accent; }
QPushButton#quiet { color: $sub; font-size: 15px; }
QPushButton#link:hover, QPushButton#quiet:hover { text-decoration: underline; color: $accent; }
QPushButton#left { border-top-right-radius: 0; border-bottom-right-radius: 0; }
QPushButton#middle { border-radius: 0; border-left: none; border-right: none; }
QPushButton#right { border-top-left-radius: 0; border-bottom-left-radius: 0; }
QPushButton#left:checked, QPushButton#middle:checked, QPushButton#right:checked {
    border: 1px solid $accent; background-color: $tint; color: $accent; font-weight: bold;
}
$spin_style
QComboBox { padding-right: 30px; }
QComboBox::drop-down { width: 26px; border: none; }
QComboBox::down-arrow { image: none; width: 0; }
QDateTimeEdit::drop-down { width: 34px; border: none; background: transparent; }
QDateTimeEdit::down-arrow { image: url(:/icons/arrow-down.svg); width: 13px; height: 10px; }
QCalendarWidget QWidget { background: $card; color: $ink; }
QCalendarWidget QToolButton { padding: 6px; color: $ink; background: $soft; }
QCalendarWidget QAbstractItemView { selection-background-color: $primary; selection-color: white; }
QCheckBox:disabled { color: $disabled; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QComboBox QAbstractItemView, QMenu {
    border: 1px solid $line; padding: 5px; background: $card; outline: 0;
    selection-color: $accent; selection-background-color: $tint;
}
QMenu::item, QComboBox QAbstractItemView::item { padding: 7px 15px; border-radius: 5px; }
QMenu::item:selected, QComboBox QAbstractItemView::item:selected { background-color: $tint; color: $accent; }
QPushButton:disabled, QComboBox:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled,
QPushButton#primary:disabled { background: $soft; color: $disabled; border-color: $line; }
QScrollArea, QWidget#scrollContent, QScrollArea > QWidget > QWidget { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 7px; margin: 0; }
QScrollBar::handle:vertical { background-color: $edge; border-radius: 3px; min-height: 25px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QTableView { background: $card; border: 1px solid $line; gridline-color: $line; alternate-background-color: $soft; }
QHeaderView::section { border: none; border-bottom: 1px solid $line; background: $soft; padding: 7px; }
QToolTip { background: $card; color: $ink; padding: 5px; border: 1px solid $edge; }
QPlainTextEdit#deviceLog { background: $soft; border: none; border-radius: 9px; padding: 9px; font-size: 14px; color: $sub; }
QTextBrowser#information {
    background: $card; color: $ink; border: 1px solid $line; border-radius: 12px;
    padding: 12px 15px; selection-background-color: $primary; selection-color: white;
}
QProgressBar { border: none; background: $soft; border-radius: 6px; }
QProgressBar::chunk { background: $accent; border-radius: 6px; }
QFrame#taskBar { background: $card; border-radius: 12px; border: 1px solid $accent; }
QFrame#notice { background: $notice_bg; border-radius: 12px; border: none; }
QFrame#notice QLabel { color: $notice_ink; }
QFrame#notice QPushButton#link { color: $notice_accent; padding: 0 7px; font-weight: bold; }
QFrame#notice QPushButton:hover { background: $notice_hover; }
""").substitute(colors, spin_style=spin_style)


def layout(kind, parent=None, margin=0, gap=0):
    box = kind(parent)
    box.setContentsMargins(*((margin,) * 4 if isinstance(margin, int) else margin))
    box.setSpacing(gap)
    return box


def column(parent=None, margin=0, gap=0):
    return layout(QVBoxLayout, parent, margin, gap)


def row(parent=None, margin=0, gap=0):
    return layout(QHBoxLayout, parent, margin, gap)


def frame(role="card"):
    f = QFrame()
    f.setObjectName(role)
    return f


def line(vertical=False):
    f = frame("divider")
    if vertical:
        f.setFixedWidth(1)
    else:
        f.setFixedHeight(1)
    return f


def label(text, role="", center=False):
    w = QLabel(str(text))
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    if center:
        w.setAlignment(Qt.AlignCenter)
    return w


def glyph(name, size=20, tint="accent"):
    w = label("", center=True)
    w.setProperty("symbol", (name, tint, size))
    w.setFixedSize(size, size)
    decorate(w)
    return w


def button(text="", symbol="", role="", height=42, handler=None, size=20, tip="", *, tint=""):
    w = QPushButton(text)
    w.setCursor(Qt.PointingHandCursor)
    w.setObjectName(role)
    w.setFixedHeight(height)
    if symbol:
        w.setProperty("symbol", (symbol, tint, size))
        w.setIconSize(QSize(size, size))
        decorate(w)
        if not text:
            w.setFixedWidth(height)
    if tip:
        w.setToolTip(tip)
        w.setAccessibleName(tip)
    if handler:
        w.clicked.connect(handler)
    return w


def decorate(w):
    symbol = w.property("symbol")
    if not symbol:
        return
    name, tint, size = symbol
    if isinstance(w, QLabel):
        w.setPixmap(pixmap(name, colors[tint], size))
    elif tint:
        w.setIcon(icon(name, colors[tint], size))
    else:
        role = w.objectName()
        color = (
            "#ffffff"
            if role == "primary"
            else colors["accent" if role in ("tool", "link") or w.isChecked() else "icon"]
        )
        w.setIcon(icon(name, color, size))


def clear(box):
    while box.count():
        item = box.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        if item.layout():
            clear(item.layout())


class Elided(QLabel):
    def __init__(self, text="", role=""):
        super().__init__()
        self.full = str(text)
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(role)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(12)
        self.set_full(text)

    def set_full(self, text):
        self.full = str(text)
        self.setToolTip(self.full)
        self._fit()

    def _fit(self):
        self.setText(self.fontMetrics().elidedText(self.full, Qt.ElideRight, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()


class Combo(QComboBox):
    def __init__(self, choices, selected=None, height=40, keyboard=False):
        super().__init__()
        self.keyboard = keyboard
        self.setProperty("hotkey", keyboard)
        self.setCursor(Qt.PointingHandCursor)
        self.setView(QListView())
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.addItems(choices)
        if selected is not None:
            self.setCurrentText(selected)
        self.setMaxVisibleItems(10)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        size = 24 if self.keyboard else 17
        p.drawPixmap(
            self.width() - size - 13,
            (self.height() - size) // 2,
            pixmap("keyboard" if self.keyboard else "down", colors["icon"], size),
        )

    def wheelEvent(self, event):
        event.ignore()


def spin_box(value, minimum, maximum, step=1, suffix=""):
    spin = QDoubleSpinBox() if isinstance(step, float) else QSpinBox()
    spin.setRange(minimum, maximum)
    spin.setSingleStep(step)
    spin.setSuffix(suffix)
    spin.setValue(value)
    spin.setKeyboardTracking(False)
    spin.setFixedHeight(36)
    spin.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    return spin
