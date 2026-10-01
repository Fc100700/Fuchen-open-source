# -*- coding: utf-8 -*-
"""Small threading helpers used by the UI."""

from .dependencies import *

class MyThread(threading.Thread):  # 多线程封装（我也看不懂反正就是这么用的）
    def __init__(self, func, *args):
        super().__init__()

        self.func = func
        self.args = args

        self.daemon = True
        self.start()  # 在这里开始

    def run(self):
        self.func(*self.args)

