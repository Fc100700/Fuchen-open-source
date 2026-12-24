# Fuchen 2.0Beta 第三方组件与来源

桌面端自有代码采用 [GPL-3.0-only](LICENSE)。原始版权及第三方许可由各权利人保留。以下记录对应此版本的源代码及随附文件。

## 桌面端

依赖的版本见 [requirements.txt](requirements.txt)。本仓库提供 Python 源码，不包含 Python 解释器、第三方 wheel 或完整的 Qt 运行库。

| 组件 | 许可信息 |
| --- | --- |
| [PyQt5 5.15.11](https://pypi.org/project/PyQt5/5.15.11/) | Riverbank Computing，使用 GPLv3 版 |
| [Qt 5](https://www.qt.io/licensing/open-source-lgpl-obligations) | 相关模块适用 LGPLv3、GPL 或其各自条款，见 [LGPLv3](licenses/LGPL-3.0.txt) |
| [Pillow 12.0.0](https://pypi.org/project/pillow/12.0.0/) | MIT-CMU |
| [pynput 1.8.1](https://pypi.org/project/pynput/1.8.1/) | LGPLv3 |
| [pywin32 311](https://pypi.org/project/pywin32/311/) | PSF 及包内各文件许可 |
| [pySerial 3.5](https://pypi.org/project/pyserial/3.5/) | BSD |
| [esptool 5.7.0](https://pypi.org/project/esptool/5.7.0/) | GPL-2.0-or-later，随附烧录桩按其各自的条款授权 |
| [esp-pylib 1.2.1](https://pypi.org/project/esp-pylib/1.2.1/) | Apache-2.0 |

`assets/qt_zh_CN.qm` 沿用 Fuchen 旧版的 Qt 简体中文翻译。翻译版权归 Qt 及原译者所有，可参阅 [Qt 翻译项目](https://code.qt.io/cgit/qt/qttranslations.git/) 及其许可说明。`fuchen_app/views/arrows_rc.py` 由 Qt 资源工具根据 [arrows.qrc](assets/arrows.qrc) 和仓库内的 SVG 生成。

## 离线烧录镜像

[assets/firmware](assets/firmware/) 包含 ESP32-S3 的引导程序、分区表、OTA 初始数据和 Fuchen HID 3 程序。四段镜像的 SHA-256 记录在 [SHA256SUMS.txt](assets/firmware/SHA256SUMS.txt)。桌面端 GPL 许可不替代这些独立固件组件的许可。

- [Fuchen HID 3 自有源码、构建脚本与串口协议](https://github.com/Fc100700/Fuchen-ESP32/tree/Fuchen-V2.0Beta) © 2026 Fc100700，采用 [Apache-2.0](licenses/Apache-2.0.txt)。[NOTICE](https://github.com/Fc100700/Fuchen-ESP32/blob/Fuchen-V2.0Beta/NOTICE) 随源码提供。
- [Arduino-ESP32 3.3.7 对应源码](https://github.com/espressif/arduino-esp32/archive/refs/tags/3.3.7.zip) 由 Espressif Systems 和贡献者提供。核心库见 [LGPL 2.1](licenses/LGPL-2.1.txt)，USB HID 等部分文件有独立的 Apache-2.0 声明。分区表根据该版本的 `tools/partitions/default.csv` 生成，OTA 初始数据来自 `tools/partitions/boot_app0.bin`。
- [ESP-IDF 87912cd291](https://github.com/espressif/esp-idf/tree/87912cd291) 及 [Arduino 预编译库](https://github.com/espressif/esp32-arduino-lib-builder/releases/download/idf-release_v5.5/esp32-arduino-libs-idf-release_v5.5-87912cd2-v3.zip) 包括引导程序和运行时组件。ESP-IDF 主要使用 Apache-2.0，部分组件另有许可。包括 [Espressif Coexist 二进制库](https://github.com/espressif/esp-coex-lib/tree/ee5cd79583c02f23e43e62931ffb55f5a4992d0f)，Copyright © 2015–2023 Espressif Systems，Apache-2.0。
- [TinyUSB](https://github.com/hathach/tinyusb) 由 Ha Thach 和贡献者提供，采用 [MIT 许可](licenses/TinyUSB-MIT.txt)。

需要修改或重新链接 Arduino 核心库时，请取用上列版本的核心库源码、配套库和固件仓库的 [build.py](https://github.com/Fc100700/Fuchen-ESP32/blob/Fuchen-V2.0Beta/build.py)。按固件仓库说明替换对应源码并选择新的输出目录，脚本将重新编译核心库、链接固件并生成镜像。
