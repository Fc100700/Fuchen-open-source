"""只统计测试区收到的左键点击，不监听全局输入。"""

from math import ceil
from time import monotonic

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QWIDGETSIZE_MAX, QDialog, QProgressBar, QSizePolicy

from .widgets import button, column, frame, glyph, label, line, row, spin_box


class ClickSpeedTest(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("点击速度测试")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(560, 398)
        self.timer = QTimer(self, interval=50, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        box = column(self, 22, 15)
        header = row(gap=9)
        header.addWidget(glyph("timer", 26))
        header.addWidget(label("点击速度测试", "section"))
        header.addStretch()
        header.addWidget(label("测试时长", "caption"))
        self.duration = spin_box(10, 1, 3600, suffix=" 秒")
        self.duration.setAccessibleName("测试时长")
        self.duration.setFixedWidth(144)
        header.addWidget(self.duration)
        self.reset_btn = button("重置", height=36, handler=self.reset)
        self.reset_btn.setAutoDefault(False)
        header.addWidget(self.reset_btn)
        box.addLayout(header)

        stats = frame()
        metrics = row(stats, (8, 16, 8, 16))

        def metric(caption):
            group = column(gap=5)
            group.addWidget(label(caption, "caption", True))
            value = label("", "score", True)
            group.addWidget(value)
            metrics.addLayout(group, 1)
            return value

        self.remaining = metric("剩余时间（秒）")
        metrics.addWidget(line(vertical=True))
        self.count = metric("点击次数")
        metrics.addWidget(line(vertical=True))
        self.speed = metric("平均速度（次/秒）")
        box.addWidget(stats)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        box.addWidget(self.progress)
        self.target = button("开始测试", role="primary", height=130, handler=self.click)
        self.target.setMaximumHeight(QWIDGETSIZE_MAX)
        self.target.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.target.setProperty("large", True)
        self.target.setAutoDefault(False)
        self.target.setFocusPolicy(Qt.NoFocus)
        box.addWidget(self.target, 1)
        self.hint = label("", "caption", True)
        box.addWidget(self.hint)
        self.duration.valueChanged.connect(self.reset)
        self.reset()

    def reset(self):
        self.timer.stop()
        self.clicks = 0
        self.duration.setEnabled(True)
        self.reset_btn.setEnabled(False)
        self.target.setEnabled(True)
        self.target.setText("开始测试")
        self.hint.setText("首次点击开始计时，不计入成绩。之后请连续左击蓝色区域。")
        self.render_stats(0)

    def click(self):
        if not self.timer.isActive():
            self.duration.interpretText()
            self.duration.setEnabled(False)
            self.reset_btn.setEnabled(True)
            self.target.setText("点击这里")
            self.hint.setText("仅统计蓝色区域内的左键点击。重置会清空本次成绩。")
            self.started = monotonic()
            self.timer.start()
        else:
            self.tick(clicked=True)

    def tick(self, clicked=False):
        # Qt 消息队列繁忙时，点击可能早于最后一次定时回调送达。
        elapsed = monotonic() - self.started
        if elapsed >= self.duration.value():
            self.timer.stop()
            elapsed = self.duration.value()
            self.target.setEnabled(False)
            self.target.setText("测试完成")
            self.hint.setText("点击「重置」可再测一次。使用连点器时，请先暂停再移开鼠标。")
            self.duration.setEnabled(True)
        elif clicked:
            self.clicks += 1
        self.render_stats(elapsed)

    def render_stats(self, elapsed):
        duration = self.duration.value()
        self.remaining.setText(f"{ceil((duration - elapsed) * 10) / 10:.1f}")
        self.count.setText(str(self.clicks))
        self.speed.setText(f"{self.clicks / elapsed:.2f}" if elapsed else "0.00")
        self.progress.setValue(int(1000 * elapsed / duration))

    def done(self, result):
        self.reset()
        super().done(result)
