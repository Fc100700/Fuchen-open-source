# -*- coding: utf-8 -*-
"""Startup configuration and runtime constants (offline build)."""

from .dependencies import *

# 纯离线版：启动时不建立任何服务器连接
OFFLINE_MODE = True
s = None
context = None


def set_variables(vars_dict, namespace=None):
    """
    通过变量名字符串动态修改指定命名空间中的变量值
    :param vars_dict: 字典格式 {变量名: 新值}
    :param namespace: 命名空间字典，默认使用全局作用域
    """
    namespace = namespace or globals()
    assignments = "; ".join([f"{k} = {repr(v)}" for k, v in vars_dict.items()])
    exec(assignments, namespace)


def TypedJSONClient(msg_type, payload):
    data = {"type": msg_type, "data": payload}
    # 发送请求
    json_data = json.dumps(data).encode("utf-8")
    header = struct.pack(">I", len(json_data))
    s.sendall(header + json_data)


def recv_json(sock):
    """接收JSON数据（带长度前缀）"""
    try:
        # 读取4字节长度头
        header = sock.recv(4)
        if len(header) != 4:
            return None
        data_len = struct.unpack(">I", header)[0]

        # 分块读取数据
        chunks = []
        bytes_received = 0
        while bytes_received < data_len:
            chunk = sock.recv(min(data_len - bytes_received, 4096))
            if not chunk:
                break
            chunks.append(chunk)
            bytes_received += len(chunk)
        return json.loads(b"".join(chunks).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"JSON解码失败: {e}")
        return {"error": "Invalid JSON"}
    except struct.error:
        return None


function.initialization()

with open("config.json", "r") as file:
    config = json.load(file)
AutoLogin = config.get("AutoLogin", False)
remember = config.get("Remember", False)
Account = config.get("Account", "") if remember else ""
Password = config.get("Password", "") if remember else ""
position_status = config["position"] != [[None, None], [None, None]]
initial = config.get("Initial", True)
positions = config.get("position", [[None, None], [None, None]])
textedit_position = positions[0]
send_position = positions[1]
del positions

Click_Times_ = 1000
Click_Pauses = 0.1
Random_list = [1, 2, 3]
handle_position = [30, -60]
Click_Pause = 0.01
res = False
Version = "V1.83"

# 离线版：不请求远程版本信息，本地版本即最新版本
formal_version = Version
formal_link = None

Number_People = "离线版"

IP = "fcyang.cn"  # IP地址192.168.2.75 47.116.75.93
Port = 30000  # 端口号
information = (
    "Fuchen V1.83 离线版\n当前为纯离线模式运行\n服务器相关功能不可用"
)
sys_list = []  # 控制台内容列表
exp_status = None
avatar_load_status = False  # 头像加载
connect_status = None
Fuchen_name, Fuchen_type, Fuchen_fullname = function.get_exefile_name()
Name = None
mode = None
avatar_date = None
exp = None
access_token = None
refresh_token = None
print("配置加载成功")
print("纯离线模式启动")


def check_process_exists(process_name):
    for process in psutil.process_iter(attrs=["pid", "name"]):
        if process.info["name"] == process_name:
            return True
    return False


# 离线版：不请求 IP 定位接口
city_name = "本地"
city_info = ["中国", "本地", "本地"]

system = platform.system()  # 系统类型
computer_name = platform.node()  # 计算机网络名称
APP_VERSION = 0x2023ABCD
# Windows API 常量
WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SC_RESTORE = 0xF120



def update_values(values):
    """Update runtime module globals from a dictionary."""
    globals().update(values)

