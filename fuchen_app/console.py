# -*- coding: utf-8 -*-
"""Console stream redirection and process-wide exception logging."""

from .dependencies import *

def log_exception(*args):
    # 记录异常信息到日志文件中
    logging.exception(
        str(time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime())) + "错误:" + str(args)
    )
    print("错误:", args)


sys.excepthook = log_exception  # 日志
with open("INFOR.log", "a") as file:
    file.write(
        str(time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime()) + "  软件运行" + "\n")
    )


class TimedStream(QObject):
    text_written = pyqtSignal(str, str)

    def __init__(self, original_stream, stream_type):
        super().__init__()
        self.original_stream = original_stream
        self.stream_type = stream_type
        self.buffer = ""
        self.history = []

    def write(self, text):
        self.buffer += text
        while "\n" in self.buffer:
            index = self.buffer.find("\n")
            line = self.buffer[:index]
            self.buffer = self.buffer[index + 1 :]
            self._process_line(line)

    def _process_line(self, line):
        """timestamp = datetime.now().strftime('[%H:%M:%S] ')
        full_line = f"{timestamp}{line}"

        self.history.append((full_line, self.stream_type))
        self.original_stream.write(f"{full_line}\n")  # 保持原始输出
        self.text_written.emit(full_line, self.stream_type)"""

        timestamp = datetime.now().strftime("[%H:%M:%S] ")
        if self.stream_type == "stderr":
            full_line = f"{timestamp}[ERROR] {line}"  # 添加错误标签
        else:
            full_line = f"{timestamp}{line}"
        self.history.append((full_line, self.stream_type))
        if self.original_stream is not None:
            self.original_stream.write(f"{full_line}\n")

        self.text_written.emit(full_line, self.stream_type)

    def flush(self):
        if self.buffer:
            self._process_line(self.buffer)
            self.buffer = ""
        # 确保原始流存在
        if self.original_stream is not None:
            self.original_stream.flush()

    def __getattr__(self, name):
        return getattr(self.original_stream, name)


# 最早初始化流重定向
stdout_stream = TimedStream(sys.stdout, "stdout")
stderr_stream = TimedStream(sys.stderr, "stderr")
sys.stdout = stdout_stream
sys.stderr = stderr_stream

function.print_fuchen()

