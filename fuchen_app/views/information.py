"""应用内帮助、软件声明与首次启动时的使用协议。"""

from html import escape

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QDialog, QTextBrowser

from .. import VERSION
from .widgets import button, column, glyph, label, row

# 需要用户重新确认协议时更新此版本，独立于程序和脚本格式的版本。
AGREEMENT_VERSION = "1.0"

AGREEMENT = (
    (
        "一、操作授权与平台规则",
        (
            "Fuchen 能录制和模拟键盘、鼠标操作。请确认你有权操作目标设备、账号和数据，"
            "并遵守适用法律和平台规则。请勿利用自动化骚扰他人、侵犯隐私或干扰服务。"
            "部分平台会限制自动化操作，违规可能导致账号受限。"
        ),
    ),
    (
        "二、录制内容与本地数据",
        (
            "录制可能包含按键、输入内容和屏幕坐标。请避开密码、验证码及他人的敏感信息。"
            "脚本以明文保存在本机，分享前请逐项检查。程序在本机保存偏好和本次确认的协议版本。"
        ),
    ),
    (
        "三、回放与连点风险",
        (
            "回放和连点会实际操作桌面。窗口、焦点或分辨率变化可能导致误发消息、提交订单或删除文件。"
            "请先检查脚本、确认停止键，并在空白窗口短时试运行。被操作的应用可能联网并发送数据。"
        ),
    ),
    (
        "四、设备与固件",
        (
            "ESP32 可作为真实键鼠向连接的电脑输入指令。烧录会覆盖原固件，选错设备或中途断电"
            "可能使设备无法启动。请核对板型和串口，先备份并校验原固件，写入时保持供电。"
        ),
    ),
    (
        "五、风险与责任",
        (
            "在法律允许的范围内，软件按现状提供，开发者不保证所有环境下的兼容性、计时精度"
            "或操作结果。请备份重要数据，并对自己选择的脚本和操作负责。各方依法承担相应责任，"
            "本协议不免除法律规定不得免除的责任。"
        ),
    ),
    (
        "六、软件许可与确认",
        (
            "本协议用于说明操作风险和数据处理方式。运行、复制、修改和分发软件的权利以相应的"
            "软件许可证为准，本协议不附加许可限制。你可以在「系统设置」中随时查阅本协议。"
        ),
    ),
)

HELP = (
    (
        "录制第一个脚本",
        (
            "在工作台点击「开始录制」，倒计时内切换到目标窗口。按 Esc 可取消倒计时。"
            "开始录制后再按 Esc 会停止并保存，空录制不会生成文件。点击「本地文件夹」可查看脚本。"
        ),
    ),
    (
        "检查脚本并回放",
        (
            "在脚本库选中脚本，查看步骤，核对窗口位置、分辨率和停止键。首次建议选择软件模拟，"
            "只回放一次。默认按 Esc 停止。导入脚本后不会自动执行，内容变化后需要重新确认。"
        ),
    ),
    (
        "定时执行脚本",
        (
            "在脚本库选好脚本和回放参数，点击「定时执行」，选择本机日期、时间并确认。"
            "一次只能预约一份，切换脚本不会改变预约。顶部可取消定时。启动延时用于提前倒计时。"
            "请保持程序运行、电脑唤醒并提前切到目标窗口。退出后预约失效，任务冲突、脚本变更或"
            "错过时间超过 5 秒时不会补跑。倒计时按 Esc 取消。"
        ),
    ),
    (
        "多窗口点击同步",
        (
            "在同步器选择或拖取主窗口，再拖取或批量勾选跟随窗口。点击「启动同步」后，"
            "切回主窗口并在客户区点击。默认 F8 暂停或继续，Esc 停止。切走时自动暂停。"
            "可选中键、滚轮和原像素映射。目标有独立控件时可用自动选择控件。"
            "投递数按消息统计，按下和松开分开计数。部分游戏忽略后台消息，请先验证一个窗口。"
        ),
    ),
    (
        "启用和停止连点",
        (
            "在工作台选择目标按键和间隔，点击「启用连点器」。按键切换模式下，按设定的快捷键"
            "开始或暂停，默认为 F8。按住连发模式下，松开触发键即可停止。点击「停用」后再录制或回放。"
        ),
    ),
    (
        "测试点击速度",
        (
            "点击工作台的「点击测速」，或在「实用工具」打开测试。选择 1 至 3600 秒的时长，"
            "点击「开始测试」后连续左击测试区。第一次点击只启动计时。每秒点击数为有效点击次数"
            "除以已用秒数。若用连点器测试，请先暂停连点再移开指针。"
        ),
    ),
    (
        "使用 ESP32 硬件",
        (
            "用数据线连接开发板原生 USB 口。在「设备管理」选择运行串口，连接后测试连接与定位。"
            "硬件回放需要 Fuchen HID 3。多屏布局变化后请重新测试定位。"
            "首次烧录前请确认设备为 ESP32-S3 N16R8，并勾选备份选项。"
        ),
    ),
    (
        "查看坐标与转换图片",
        (
            "在「实用工具」点击「开始实时查看」，移动指针查看窗口信息，按右键或 Esc 退出。"
            "转换图片时可留空输出目录以保存到原文件夹。动画仅转换首帧，重名文件会自动编号。"
        ),
    ),
)

STATEMENT = (
    (
        "软件用途",
        (
            f"Fuchen 浮沉 {VERSION} 是 Windows 本地键鼠自动化工具。你可以录制和回放操作、"
            "预约定时回放、同步窗口点击、设置连点、测试点击速度，也可以连接兼容的 ESP32 设备。"
            "软件模拟和同步器无需开发板。"
        ),
    ),
    (
        "网络与隐私",
        (
            "本版本无需账号，不主动联网或上传脚本。「检查更新」暂未启用。"
            "回放和连点可能触发其他应用发送消息或联网，请留意当前窗口和输入焦点。"
        ),
    ),
    (
        "本地文件",
        (
            "fuchen.json 保存设置、使用协议确认版本、最近使用记录、脚本确认摘要和回放参数。"
            "录制文件默认保存在 scripts 目录。「清除使用记录」会清除脚本使用时间、回放参数和"
            "脚本确认记录，保留脚本文件和协议确认。点击测速结果仅在测试窗口内显示。"
        ),
    ),
    (
        "测量与设备",
        (
            "测速只统计测试区收到的左键点击。系统负载、USB 传输和窗口响应速度都可能影响结果。"
            "硬件回放时，动作会通过串口发送到开发板，暂存在内存中。固件备份可能含有设备私有数据，请妥善保管。"
        ),
    ),
    (
        "开源许可",
        (
            "Fuchen 桌面端自有代码 © 2026 Fc100700，采用 GNU GPL 第 3 版（GPL-3.0-only）。"
            "你可以按许可条款运行、修改和再分发程序。软件在法律允许的范围内按现状提供，不附带担保。"
            "Fuchen HID 3 自有固件源码采用 Apache-2.0。许可全文及第三方说明见项目目录的 LICENSE 和 THIRD_PARTY_NOTICES.md。"
        ),
    ),
    (
        "第三方组件",
        (
            "本程序使用 PyQt5、Qt、Pillow、pynput、pywin32、pySerial、esptool 和 esp-pylib 等组件。"
            "固件使用 Arduino-ESP32 和 TinyUSB。各组件保留原版权声明，适用各自的许可证。"
        ),
    ),
)

DOCUMENTS = {"使用帮助": HELP, "软件声明": STATEMENT, "使用协议": AGREEMENT}


class InformationDialog(QDialog):
    def __init__(self, title, parent=None, *, first_run=False):
        super().__init__(parent)
        self.setWindowTitle(f"Fuchen {title}")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(690, 560)
        self.setMinimumSize(495, 340)
        box = column(self, 22, 16)
        header = row(gap=11)
        header.addWidget(glyph("logo", 32))
        header.addWidget(label(self.windowTitle(), "section"))
        header.addStretch()
        version = f"协议版本 {AGREEMENT_VERSION}" if title == "使用协议" else f"版本 {VERSION}"
        header.addWidget(label(version, "caption"))
        box.addLayout(header)

        self.text = QTextBrowser()
        self.text.setObjectName("information")
        self.text.setOpenLinks(False)
        self.text.setHtml(
            "".join(
                f'<p style="margin: 0 0 5px"><b>{escape(heading)}</b></p>'
                f'<p style="line-height: 145%; margin: 0 0 16px">{escape(body)}</p>'
                for heading, body in DOCUMENTS[title]
            )
        )
        box.addWidget(self.text, 1)
        actions = row(gap=12)
        if first_run:
            self.consent = QCheckBox("我已阅读并确认《Fuchen 使用协议》，了解上述操作风险")
            self.consent.setCursor(Qt.PointingHandCursor)
            box.addWidget(self.consent)
            actions.addStretch()
            self.decline = button("退出程序", handler=self.reject)
            self.decline.setAutoDefault(False)
            actions.addWidget(self.decline)
            self.proceed = button("确认并继续", role="primary", handler=self.accept)
            self.proceed.setAutoDefault(False)
            self.proceed.setEnabled(False)
            self.consent.toggled.connect(self.proceed.setEnabled)
            actions.addWidget(self.proceed)
        else:
            actions.addStretch()
            actions.addWidget(button("关闭", height=38, handler=self.reject))
        box.addLayout(actions)
