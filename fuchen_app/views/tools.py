from pathlib import Path

from PIL import Image, ImageOps
from PyQt5.QtWidgets import QApplication, QFileDialog, QLineEdit, QWidget

from ..config_store import local_path
from ..runtime import State
from .screen_mask import ScreenMask
from .widgets import Combo, Elided, button, column, frame, glyph, label, line, row

FORMATS = {"PNG": "PNG", "JPG": "JPEG", "WEBP": "WEBP", "GIF": "GIF", "PDF": "PDF", "BMP": "BMP"}


def convert_image(source, target, fmt):
    source, target = local_path(source), local_path(target)
    if not source.is_file() or not target.is_dir():
        raise ValueError("请选择图片文件和有效的输出文件夹。")
    with Image.open(source, formats=("JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF")) as original:
        image = ImageOps.exif_transpose(original).convert("RGBA")
        if fmt in ("JPG", "PDF", "BMP"):
            white = Image.new("RGB", image.size, "white")
            white.paste(image, mask=image.getchannel("A"))
            image = white
        for i in range(1, 10001):
            name = source.stem if i == 1 else f"{source.stem} ({i})"
            path = target / f"{name}.{fmt.lower()}"
            try:
                stream = path.open("xb")
            except FileExistsError:
                continue
            try:
                with stream:
                    image.save(stream, format=FORMATS[fmt], quality=95)
                return path
            except Exception:
                path.unlink(missing_ok=True)
                raise
    raise FileExistsError("同名文件过多，请更换输出目录。")


class ToolsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.mask = ScreenMask(window)
        self.mask.changed.connect(self.show_info)
        self.mask.finished.connect(window.runtime.end_pick)
        layout = column(self, gap=12)
        speed = frame()
        quick = row(speed, (20, 12, 20, 12), 10)
        quick.addWidget(glyph("timer", 26))
        quick.addWidget(label("点击速度测试", "subheading"))
        quick.addSpacing(5)
        quick.addWidget(label("在独立窗口统计点击次数和每秒点击数。", "caption"))
        quick.addStretch()
        self.speed_test = button("打开测试", height=38, handler=window.open_click_test)
        quick.addWidget(self.speed_test)
        layout.addWidget(speed)
        box = row(gap=14)
        layout.addLayout(box, 1)
        left, right = frame(), frame()
        box.addWidget(left, 55)
        box.addWidget(right, 45)
        media = column(left, 20, 6)
        point = column(right, 20, 6)
        for panel, name, symbol in ((media, "图片格式转换", "image"), (point, "坐标与窗口", "target")):
            title = row(gap=10)
            title.addWidget(glyph(symbol, 26))
            title.addWidget(label(name, "section"))
            title.addStretch()
            panel.addLayout(title)
            panel.addStretch()
        self.path = QLineEdit()
        self.out = QLineEdit()
        for field, title, placeholder, handler in (
            (self.path, "源图片", "选择本机图片", self.choose_picture),
            (self.out, "输出目录", "默认保存至原文件夹", self.choose_folder),
        ):
            media.addWidget(label(title))
            field.setPlaceholderText(placeholder)
            field.setFixedHeight(42)
            field.setClearButtonEnabled(True)
            select = row(gap=8)
            select.addWidget(field, 1)
            select.addWidget(button("", "folder", height=42, handler=handler, tip=title))
            media.addLayout(select)
            media.addStretch()
        media.addWidget(label("目标格式"))
        self.format = Combo(list(FORMATS), height=42)
        media.addWidget(self.format)
        media.addStretch()
        media.addWidget(line())
        media.addWidget(label("动画只转换首帧，重名文件会自动编号。", "tiny"))
        media.addSpacing(5)
        media.addWidget(button(" 开始转换", "image", "primary", 48, self.convert))
        self.values = []
        self.copies = []
        for name in ("窗口标题", "窗口句柄", "屏幕坐标", "窗口客户区坐标"):
            point.addWidget(label(name, "caption"))
            info = row(gap=8)
            value = Elided("未拾取", "bold")
            self.values.append(value)
            info.addWidget(value, 1)
            copy = button("", "copy", "plain", 31, lambda _, v=value: self.copy(v), 18, "复制")
            copy.setEnabled(False)
            self.copies.append(copy)
            info.addWidget(copy)
            point.addLayout(info)
            point.addStretch()
        point.addWidget(line())
        point.addWidget(label("移动鼠标实时查看，右键或 Esc 退出。", "tiny"))
        point.addSpacing(5)
        self.pick = button(" 开始实时查看", "target", "primary", 48, self.toggle_pick)
        point.addWidget(self.pick)

    def copy(self, value):
        QApplication.clipboard().setText(value.full)
        self.window.notice("已复制。")

    def toggle_pick(self):
        runtime = self.window.runtime
        if runtime.state == State.PICKING:
            self.mask.close()
        elif runtime.begin_pick():
            try:
                self.mask.start()
            except (OSError, RuntimeError) as exc:
                self.mask.close()
                runtime.end_pick()
                self.window.notice(f"无法开始实时查看。{exc}")

    def show_info(self, info):
        if info is None:
            values = ("未拾取",) * 4
        else:
            x, y = info.screen
            a, b = info.client
            values = (info.title or "无标题", info.handle, f"{x},{y}", f"{a},{b}")
        for widget, copy, value in zip(self.values, self.copies, values):
            widget.set_full(value)
            copy.setEnabled(info is not None)

    def hideEvent(self, event):
        if self.mask.timer.isActive():
            self.mask.close()
        super().hideEvent(event)

    def choose_picture(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择图片",
            str(self.window.store.root),
            "图片 (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff)",
        )
        if path:
            self.path.setText(path)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "输出目录", str(self.window.store.root))
        if folder:
            self.out.setText(folder)

    def convert(self):
        try:
            path = Path(self.path.text())
            result = convert_image(path, self.out.text() or path.parent, self.format.currentText())
            self.window.notice(
                "已转换为 " + result.name,
                [("打开文件夹", lambda: self.window.open_folder(result.parent))],
            )
        except (ValueError, OSError, Image.DecompressionBombError, SyntaxError, MemoryError) as exc:
            self.window.notice(f"转换失败。{exc}")

    def sync(self):
        state = self.window.runtime.state
        self.pick.setEnabled(state in (State.IDLE, State.PICKING))
        self.pick.setText(" 结束实时查看" if state == State.PICKING else " 开始实时查看")
