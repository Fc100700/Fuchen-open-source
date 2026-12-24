"""工作台背景。控件保持原生布局，右侧键帽和指针随面板缩放。"""

from PyQt5.QtCore import QPointF, QRectF, Qt, QByteArray
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QWidget

from .widgets import button, column, label, row

ART = b"""<svg width="230" height="230" viewBox="0 0 230 230">
<defs>
 <linearGradient id="side" x1="0" y1="0.4" x2="0.97" y2="0.7">
  <stop offset="0" stop-color="#e3edff"/><stop offset=".25" stop-color="#ccdcff"/>
  <stop offset=".6" stop-color="#b3ccff"/><stop offset=".77" stop-color="#8caef7"/>
  <stop offset=".86" stop-color="#c7d7ff"/><stop offset="1" stop-color="#9dbbfa"/>
 </linearGradient>
 <linearGradient id="cap" x1="0" y1="0.1" x2=".7" y2="1">
  <stop offset="0" stop-color="white"/><stop offset=".32" stop-color="#f0f5ff"/>
  <stop offset=".8" stop-color="#e3ecff"/><stop offset="1" stop-color="#c6dbff"/>
 </linearGradient>
 <linearGradient id="arrow" x1="0" y1="0.8" x2="1" y2="0.1">
  <stop offset="0" stop-color="#7ac5ff"/><stop offset=".26" stop-color="#4083fc"/>
  <stop offset=".5" stop-color="#1f68f5"/><stop offset=".84" stop-color="#35c9ff"/>
  <stop offset="1" stop-color="#bef9ff"/>
 </linearGradient>
 <linearGradient id="edge" x1="0" y1="0.35" x2="1" y2="0.6">
  <stop offset="0" stop-color="#0651dd"/><stop offset=".38" stop-color="#167fff"/>
  <stop offset=".6" stop-color="#064af1"/><stop offset="1" stop-color="#269fff"/>
 </linearGradient>
 <radialGradient id="shadow"><stop offset="0" stop-color="#165bdf" stop-opacity=".58"/>
  <stop offset="1" stop-color="#165bdf" stop-opacity="0"/></radialGradient>
</defs>
<path d="M52 61C101 14 153 20 156 67 M63 117C12 154 25 189 89 189"
 fill="none" stroke="#3175ff" stroke-width="1.6" stroke-dasharray="4 3"/>
<g transform="translate(105 59) rotate(9 51 40)">
 <ellipse cx="60" cy="76" rx="76" ry="33" fill="url(#shadow)"/>
 <path d="M1 49L17 8Q20-1 30 0L80 0Q86 0 91 5L103 19Q109 26 105 37L92 68Q89 78 77 78H17Q4 78 2 69Z" fill="url(#side)"/>
 <path d="M2 45L17 8Q20-1 30 0H79Q93 0 88 13L74 48Q71 55 61 55H10Q-2 55 2 45Z" fill="url(#cap)" stroke="white" stroke-width="1.3"/>
 <path d="M57 21l-3 8q-1 3-5 3H31m8-6-9 6 6 5" fill="none" stroke="#526ba6" stroke-linejoin="round" stroke-linecap="round" stroke-width="3.4"/>
</g>
<g transform="translate(63 119) rotate(9 51 40)">
 <ellipse cx="62" cy="77" rx="77" ry="30" fill="url(#shadow)"/>
 <path d="M1 49L17 8Q20-1 30 0L80 0Q86 0 91 5L103 19Q109 26 105 37L92 68Q89 78 77 78H17Q4 78 2 69Z" fill="url(#side)"/>
 <path d="M2 45L17 8Q20-1 30 0H79Q93 0 88 13L74 48Q71 55 61 55H10Q-2 55 2 45Z" fill="url(#cap)" stroke="white" stroke-width="1.3"/>
</g>
<g transform="translate(5 26)">
 <ellipse cx="53" cy="83" rx="55" ry="25" fill="url(#shadow)" transform="rotate(-15 53 83)"/>
 <path d="M4 4Q0 5 1 14L16 88Q19 96 26 94L46 74 62 91Q66 95 72 91L83 82Q87 78 84 72L70 55 87 51Q94 50 91 41Z" fill="url(#edge)"/>
 <path d="M5 9Q3-1 13 3L87 38Q96 43 87 46L63 53 82 73Q86 77 81 80L72 87Q67 91 63 86L44 65 26 84Q21 90 20 81Z" fill="url(#arrow)" stroke="white" stroke-width="1.4" stroke-linejoin="round"/>
 <path d="M10 8L84 42 57 51 76 74 44 60 24 80Z" fill="white" fill-opacity=".09"/>
</g>
</svg>"""


class Hero(QWidget):
    def __init__(self, window):
        super().__init__()
        self.art = QSvgRenderer(QByteArray(ART), self)
        box = column(self, (26, 4, 10, 8))
        box.addStretch()
        box.addWidget(label("键鼠录制", "heroTitle"))
        box.addSpacing(7)
        box.addWidget(label("录制鼠标和键盘操作，保存到本地", "heroSub"))
        box.addSpacing(27)
        actions = row(gap=11)
        self.record = button(" 开始录制", "record", "primary", 46, window.record, 23)
        self.open = button(" 打开脚本", "folder", "", 46, window.import_script, 22)
        for b in (self.record, self.open):
            b.setFixedWidth(133)
            actions.addWidget(b)
        actions.addStretch()
        box.addLayout(actions)
        box.addStretch()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 15, 15)
        p.setClipPath(clip)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, QColor("#eaf2ff"))
        grad.setColorAt(0.6, QColor("#d4e7ff"))
        grad.setColorAt(1, QColor("#afd3ff"))
        p.fillPath(clip, grad)
        shine = QRadialGradient(QPointF(rect.width() * 0.8, rect.height() * 0.45), rect.width() * 0.45)
        shine.setColorAt(0, QColor(244, 250, 255, 140))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(clip, shine)
        p.save()
        scale = min((self.width() - 270) / 240, self.height() / 241)
        p.translate(self.width() - 232 * scale, (self.height() - 230 * scale) / 2)
        p.scale(scale, scale)
        grid = QLinearGradient(-40, 0, 220, 0)
        grid.setColorAt(0, QColor(255, 255, 255, 0))
        grid.setColorAt(1, QColor(255, 255, 255, 155))
        p.setPen(QPen(grid, 0.7))
        for i in range(-500, 550, 16):
            p.drawLine(-40, i, 240, i)
        for i in range(-420, 620, 35):
            p.drawLine(i + 385, -500, i - 385, 500)
        self.art.render(p, QRectF(0, 0, 230, 230))
        p.translate(114, 159)
        p.rotate(9)
        p.shear(-0.32, 0)
        p.setPen(QColor("#4c639d"))
        f = QFont("Segoe UI")
        f.setPixelSize(21)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(-34, -26, 61, 30), Qt.AlignCenter, "Ctrl")
        p.restore()
        p.setClipping(False)
        p.setPen(QPen(QColor("#c8ddff"), 1))
        p.drawPath(clip)
