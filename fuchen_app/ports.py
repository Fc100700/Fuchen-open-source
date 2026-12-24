"""设备枚举不会打开串口。"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Port:
    name: str
    vid: int | None
    pid: int | None
    serial: str
    location: str
    desc: str

    @property
    def runtime(self):
        return (self.vid, self.pid) in ((0x303A, 0x4005), (0x046D, 0xC084))

    @property
    def native(self):
        return (self.vid, self.pid) == (0x303A, 0x1001)

    @property
    def label(self):
        if self.runtime:
            detail = "Fuchen HID 3" if self.vid == 0x303A else "S3 HID 运行串口"
        elif self.native:
            detail = "USB Serial/JTAG"
        else:
            detail = re.sub(r"\s*\(" + re.escape(self.name) + r"\)\s*$", "", self.desc)
        return f"{self.name}   ·   {detail or 'USB 串口'}"


def scan_ports():
    """只枚举 USB 设备。刷新时不会打开串口或复位设备。"""
    from serial.tools import list_ports

    return [
        Port(p.device, p.vid, p.pid, p.serial_number or "", p.location or "", p.description or "")
        for p in sorted(list_ports.comports())
        if p.vid is not None
        or "USB" in (p.hwid or "").upper()
        or "USB" in (p.description or "").upper()
    ]


def choose_port(ports, previous):
    candidates = [p for p in ports if p.native]
    if previous in ports and not (previous.runtime and len(candidates) == 1):
        return previous
    if len(candidates) == 1:
        return candidates[0]
    if len(ports) == 1:
        return ports[0]
    return None
