"""按当前主题和设备缩放绘制线性图标。"""

from functools import lru_cache
from PyQt5.QtCore import QByteArray, Qt, QRectF
from PyQt5.QtGui import QIcon, QPainter, QPainterPath, QPixmap
from PyQt5.QtSvg import QSvgRenderer

from ..config_store import ASSETS

PATHS = {
    "sync": "M3 10V6q0-2 2-2h13l-3-3m3 3-3 3 M21 14v4q0 2-2 2H6l3 3m-3-3 3-3 M7 10h10v4H7z",
    "grid": "M5 3h4q1.5 0 1.5 1.5v4Q10.5 10 9 10H5q-1.5 0-1.5-1.5v-4Q3.5 3 5 3z M15 3h4q1.5 0 1.5 1.5v4Q20.5 10 19 10h-4q-1.5 0-1.5-1.5v-4Q13.5 3 15 3z M5 14h4q1.5 0 1.5 1.5v4Q10.5 21 9 21H5q-1.5 0-1.5-1.5v-4Q3.5 14 5 14z M15 14h4q1.5 0 1.5 1.5v4Q20.5 21 19 21h-4q-1.5 0-1.5-1.5v-4Q13.5 14 15 14z",
    "library": "M5 6h8l4 4v9q0 2-2 2H5q-2 0-2-2V8q0-2 2-2z M7 6V5q0-2 2-2h8l4 4v9q0 2-2 2h-2 M7 12h6m-6 4h4",
    "device": "M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
    "tools": "M4 7h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V9q0-2 2-2z M7 7V5q0-2 2-2h6q2 0 2 2v2 M2 12h20M10 12v2h4v-2",
    "folder": "M4 5h5l3 3h8q2 0 2 2v8q0 2-2 2H4q-2 0-2-2V7q0-2 2-2z",
    "settings": "M10 2h4l.7 2.6 2 .9 2.4-1.2 2.2 3.6-2 2v3.5l2 2-2.2 3.8-2.7-.9-1.9 1-.6 2.7h-4l-.7-2.7-2-1-2.5 1-2.2-3.7 2-2v-3.5l-2-2L5 4.4l2.5 1 1.8-.8z M8.5 12a3.5 3.5 0 1 0 7 0 3.5 3.5 0 1 0-7 0",
    "timer": "M4 14a8 8 0 1 0 16 0 8 8 0 1 0-16 0 M9 2h6 M12 2v4 M18 8l2-2 M12 14l3-4",
    "mouse": "M4.5 9.5a7.5 7.5 0 0 1 15 0v5a7.5 7.5 0 0 1-15 0z M12 3v6",
    "keyboard": "M3 5h18q1 0 1 1v12q0 1-1 1H3q-1 0-1-1V6q0-1 1-1z M6 9h.1M10 9h.1M14 9h.1M18 9h.1M8 12h.1M12 12h.1M16 12h.1 M8 15h8",
    "power": "M12 2v9 M6 5a9 9 0 1 0 12 0",
    "file": "M5 2h9l5.5 5.5V20q0 2-2 2H5q-1.5 0-1.5-2V4q0-2 1.5-2z M14 2v6h5 M8.5 12l-2 2 2 2m6-4 2 2-2 2m-2-5-2 6",
    "record": "M2.5 12a9.5 9.5 0 1 0 19 0 9.5 9.5 0 1 0-19 0",
    "play": "M5 4.7q0-2.3 2.3-1L20 11q1.5 1 0 2L7.3 20.3Q5 21.6 5 19.3z",
    "more": "M5 12h.01M12 12h.01M19 12h.01",
    "pin": "M14 2l8 8-4 1-4 4v5L4 10h5l4-4zM9 15l-7 7",
    "pinned": "M7 3h10l-2 3v5l4 4H5l4-4V6zM12 15v7",
    "min": "M3 12h18",
    "max": "M3 3h18v18H3z",
    "restore": "M4 8h12v12H4z M8 7V4h12v12h-3",
    "close": "M4 4l16 16M4 20L20 4",
    "next": "M9 5l7 7-7 7",
    "down": "M5 9l7 7 7-7",
    "search": "M2 10a8 8 0 1 0 16 0 8 8 0 1 0-16 0M16 16l6 6",
    "sort": "M6 3v18m-4-4 4 4 4-4 M18 21V3m-4 4 4-4 4 4",
    "edit": "M3 16l13-13q1-1 2 0l3 3q1 1 0 2L8 21H3zM14 21h7",
    "list": "M3 5h.4M3 12h.4M3 19h.4M8 5h13M8 12h13M8 19h13",
    "info": "M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M12 11v5M12 7v.2",
    "copy": "M8 8h13v13H8z M4 16H3V3h13v1",
    "target": "M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0M12 1v6m0 10v6M1 12h6m10 0h6",
    "image": "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM3 18l6-6 4 4 3-3 5 5 M13 8a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0",
    "check": "M4 12l5 5L20 6",
}


@lru_cache(maxsize=384)
def pixmap(name, color, size):
    px = QPixmap(size * 2, size * 2)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    if name == "logo":
        shape = QPainterPath()
        rect = QRectF(px.rect())
        shape.addRoundedRect(rect, size * 0.46, size * 0.46)
        p.setClipPath(shape)
        p.drawPixmap(px.rect(), QPixmap(str(ASSETS / "fc.png")))
    else:
        inner = f'<circle cx="12" cy="12" r="4.3" fill="{color}"/>' if name == "record" else ""
        fill = color if name == "pinned" else "none"
        width = 3.2 if name == "more" else 1.9
        svg = (
            f'<svg viewBox="0 0 24 24" width="24" height="24">'
            f'<path d="{PATHS[name]}" stroke="{color}" fill="{fill}" stroke-width="{width}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>{inner}</svg>'
        )
        QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    px.setDevicePixelRatio(2)
    return px


def icon(name, color, size):
    return QIcon(pixmap(name, color, size))
