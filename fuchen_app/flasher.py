"""Fuchen HID 3 离线烧录。只在打开烧录功能时加载 esptool。"""

import hashlib
import os
import re
import traceback
from dataclasses import dataclass

import esptool
from esp_pylib.logger import EspLog, EspLogBase
from PyQt5.QtCore import QThread, pyqtSignal

from .config_store import ASSETS
from .ports import scan_ports

FIRMWARE = ASSETS / "firmware"
FLASH_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Image:
    address: int
    name: str
    size: int
    sha256: str


# 哈希固定在程序中。即使同时替换外部校验清单，也不能跳过检查。
IMAGES = (
    Image(
        0x0000,
        "bootloader.bin",
        19984,
        "5403ba8cdf81cbb47f2debe13c0f5ff5903540075ccaf3fac65f0ee68213cb7d",
    ),
    Image(
        0x8000,
        "partitions.bin",
        3072,
        "148b959cbff1c38aa8e1d5c0ba9d612c54997b945e56a63f41223eef650653a1",
    ),
    Image(
        0xE000,
        "boot_app0.bin",
        8192,
        "f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0",
    ),
    Image(
        0x10000,
        "FuchenHID.bin",
        370848,
        "2af2d06de5f6d7c9fd7ed31a2eaf0bf895afa5be591aeb69eba52fb2dd1a882c",
    ),
)


class CheckError(Exception):
    """可以直接显示给用户的错误。"""


def load_images(folder=None):
    """校验和烧录使用同一份内存快照，防止烧录时文件被替换。"""
    pairs = []
    for part in IMAGES:
        try:
            data = ((folder or FIRMWARE) / part.name).read_bytes()
        except OSError as exc:
            raise CheckError(f"无法读取 {part.name}，请检查 assets/firmware 文件夹。") from exc
        if len(data) != part.size or hashlib.sha256(data).hexdigest() != part.sha256:
            raise CheckError(f"{part.name} 校验失败，请重新获取原版固件。")
        pairs.append((part.address, data))
    return pairs


def save_backup(dest, data):
    """排他创建，避免覆盖现有备份。只有落盘后回读一致才允许继续。"""
    try:
        handle = dest.open("xb")
    except FileExistsError as exc:
        raise CheckError("备份文件已存在，请重新选择位置。") from exc
    except OSError as exc:
        raise CheckError("无法创建备份，请检查目录权限和剩余空间。") from exc
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if dest.read_bytes() != data:
            raise OSError("备份文件回读不一致")
    except OSError as exc:
        try:
            dest.unlink()
        except OSError:
            pass
        raise CheckError("备份未能完整保存，已停止烧录。") from exc


class ToolLog(EspLogBase):
    """把 esptool 的消息和实际传输进度转发到 Qt，不解析终端进度条。"""

    def __init__(self, info, progress):
        self.info = info
        self.emit_progress = progress
        self.phase = ""
        self.start = 0
        self.last = -1

    def print(self, *args, **kwargs):
        message = kwargs.get("sep", " ").join(map(str, args)).strip()
        if message and message not in (".", "_"):
            self.info(message)

    def note(self, message, **kwargs):
        self.print(message)

    hint = note

    def warn(self, *args, **kwargs):
        self.print("警告", *args)

    warning = warn

    def err(self, *args, **kwargs):
        self.print("错误", *args)

    error = err

    def debug(self, *args, **kwargs):
        pass

    def set_verbosity(self, mode):
        pass

    def stage(self, finish=False):
        pass

    def progress_bar(self, cur_iter, total_iters, prefix="", suffix="", bar_length=30):
        if self.phase == "backup":
            ratio = cur_iter / max(total_iters, 1)
            pct = 8 + int(54 * min(1, ratio))
            label = f"正在备份原固件    {cur_iter / 1048576:.1f} / 16 MB"
        elif self.phase == "flash":
            # esptool 的写入进度按压缩块报告，地址对应未压缩数据的末尾。
            match = re.search(r"0x([0-9a-fA-F]+)", prefix)
            if not match:
                return
            end = int(match.group(1), 16)
            done = 0
            for index, part in enumerate(IMAGES, start=1):
                if part.address < end <= part.address + part.size:
                    done += end - part.address
                    break
                done += part.size
            else:
                return
            pct = self.start + int((91 - self.start) * done / sum(i.size for i in IMAGES))
            label = f"正在写入 {part.name}    {index} / 4"
        else:
            return
        if pct > self.last:
            self.last = pct
            self.emit_progress(pct, label)


def operate(port, baud, write, backup, info, progress):
    """单次任务只使用用户选定的串口。未知芯片、容量或受保护的设备均不写入。"""
    if port is None or port.runtime:
        raise CheckError("请先让开发板进入下载模式，再选择下载串口。")
    if esptool.__version__ != "5.7.0":
        raise CheckError("请按 requirements.txt 安装 esptool 5.7.0。")
    pairs = None
    if write:
        progress(1, "正在校验固件文件")
        pairs = load_images()
        info("4 个固件文件均已通过 SHA-256 校验。")
    if port not in scan_ports():
        raise CheckError("串口已变化，请刷新列表，重新选择要操作的设备。")

    before = "no-reset" if port.native else "default-reset"
    info(f"{port.label}    {baud} bps    {before}")
    progress(3, f"正在连接 {port.name}")
    logger = ToolLog(info, progress)
    previous = EspLog.instance
    EspLog.set_logger(logger)
    try:
        with esptool.connect_esp(
            port=port.name, chip="auto", initial_baud=115200, before=before, connect_attempts=3
        ) as rom:
            if rom.CHIP_NAME != "ESP32-S3":
                raise CheckError(f"检测到 {rom.CHIP_NAME}，此固件只适用于 ESP32-S3。")
            if (
                rom.secure_download_mode
                or rom.get_secure_boot_enabled()
                or rom.get_flash_encryption_enabled()
            ):
                raise CheckError("设备启用了安全下载、安全启动或 Flash 加密，已停止操作。")
            progress(6, "正在检查芯片与 Flash 容量")
            info(rom.get_chip_description())
            info("  ·  ".join(rom.get_chip_features()))
            mac = ":".join(f"{x:02X}" for x in rom.read_mac())
            info(f"MAC  {mac}")
            if write:
                esp = esptool.run_stub(rom)
                if baud > 115200:
                    esp.change_baud(baud)
            else:
                esp = rom
            esptool.attach_flash(esp)
            capacity = esptool.detect_flash_size(esp)
            info(f"Flash  {capacity or '未识别'}")
            if esptool.flash_size_bytes(capacity) != FLASH_BYTES:
                raise CheckError(f"检测到的 Flash 容量为 {capacity or '未知'}，此版本要求 16 MB。")
            if not write:
                return f"检测通过    ESP32-S3  ·  16 MB Flash  ·  {mac}"
            if backup:
                logger.phase = "backup"
                progress(8, "正在备份原固件，请保持连接")
                old = esptool.read_flash(esp, 0, FLASH_BYTES)
                if not old or len(old) != FLASH_BYTES:
                    raise CheckError("读取的原固件长度异常，未开始写入。")
                progress(63, "正在核对备份与设备内容")
                if esp.flash_md5sum(0, FLASH_BYTES) != hashlib.md5(old).hexdigest():
                    raise CheckError("备份与设备内容不一致，未开始写入。")
                save_backup(backup, old)
                info(f"完整备份已验证并保存至 {backup}")
                info(f"备份 SHA-256  {hashlib.sha256(old).hexdigest()}")
                del old
            logger.start = 65 if backup else 9
            logger.phase = "flash"
            progress(logger.start, "正在写入固件，请勿断电")
            esptool.write_flash(esp, pairs, erase_all=False, compress=True)
            logger.phase = "verify"
            progress(93, "正在核对设备上的 4 段固件")
            esptool.verify_flash(esp, pairs)
            progress(98, "校验通过，正在重启设备")
            try:
                esptool.reset_chip(esp, "hard-reset")
            except Exception as exc:
                info(f"自动复位未完成，需手动复位。{exc}")
                return "烧录和校验已完成，请按一下 EN / RESET 启动。"
            return "烧录和校验已完成。若未自动启动，请按一下 EN / RESET。"
    finally:
        EspLog.set_logger(previous)


def error_hint(exc):
    if isinstance(exc, CheckError):
        return str(exc)
    detail = str(exc).lower()
    if any(k in detail for k in ("permission", "access is denied", "拒绝访问", "busy", "in use")):
        return "无法打开串口，请关闭串口监视器及占用该端口的程序。"
    if any(k in detail for k in ("md5", "mismatch", "verification failed")):
        return "写入校验未通过，请检查数据线并降低波特率后重新烧录。"
    if any(
        k in detail
        for k in (
            "connect",
            "packet",
            "sync",
            "no serial data",
            "serial port",
            "timeout",
            "timed out",
        )
    ):
        return "连接失败，请检查串口和 USB 数据线，重新进入下载模式后再试。"
    return "操作未完成，请查看日志并检查连接。"


class Job(QThread):
    info = pyqtSignal(str)
    progress = pyqtSignal(int, str)

    def __init__(self, port, baud, write, backup, board):
        super().__init__()
        self.board = board
        self.params = (port, baud, write, backup)
        self.success = False
        self.message = "操作意外中断，请查看日志。"

    def run(self):
        try:
            self.board.close()
            self.message = operate(*self.params, self.info.emit, self.progress.emit)
            self.success = True
        except Exception as exc:
            self.message = error_hint(exc)
            self.info.emit(traceback.format_exc().strip())
