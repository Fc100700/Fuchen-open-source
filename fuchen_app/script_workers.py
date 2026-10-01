# -*- coding: utf-8 -*-
"""Workers for recording and replaying automation scripts."""

from .dependencies import *
from .audio import play_prompt_sound

def get_mouse_screen_bounds():
    try:
        left = int(win32api.GetSystemMetrics(getattr(win32con, "SM_XVIRTUALSCREEN", 76)))
        top = int(win32api.GetSystemMetrics(getattr(win32con, "SM_YVIRTUALSCREEN", 77)))
        width = int(win32api.GetSystemMetrics(getattr(win32con, "SM_CXVIRTUALSCREEN", 78)))
        height = int(win32api.GetSystemMetrics(getattr(win32con, "SM_CYVIRTUALSCREEN", 79)))
        if width > 0 and height > 0:
            return left, top, width, height
    except Exception:
        pass

    size = pyautogui.size()
    return 0, 0, max(1, int(size[0])), max(1, int(size[1]))

class ScriptRecordWorker(QObject):
    finished = pyqtSignal(bool, str, object)

    def __init__(
        self,
        file_path,
        wait_time,
        end_key_text,
        screen_left,
        screen_top,
        screen_width,
        screen_height,
    ):
        super().__init__()
        self.file_path = file_path
        self.wait_time = wait_time
        self.end_key_text = end_key_text
        self.screen_left = int(screen_left)
        self.screen_top = int(screen_top)
        self.screen_width = max(1, int(screen_width))
        self.screen_height = max(1, int(screen_height))

    @staticmethod
    def _resolve_end_key(end_key_text):
        end_key_map = {
            "ESC": Key.esc,
            "F8": Key.f8,
            "F9": Key.f9,
            "F10": Key.f10,
            "END": Key.end,
        }
        return end_key_map.get(end_key_text, Key.esc)

    def run(self):
        mouse_listener = None
        keyboard_listener = None
        cursor_position = None
        success = True
        error_text = ""

        try:
            time.sleep(self.wait_time)
            play_prompt_sound("C:\\Windows\\Media\\Windows Notify Messaging.wav")

            current_position = pyautogui.position()
            cursor_position = (current_position.x, current_position.y)
            print("开始记录自动脚本")

            records = []
            end_key = self._resolve_end_key(self.end_key_text)

            last_time = time.perf_counter()
            last_move_time = last_time
            last_move_position = None

            move_sample_ms = 12
            move_min_delta = 3

            def append_record(event_type, action, data):
                nonlocal last_time
                current_time = time.perf_counter()
                interval = max(0, int((current_time - last_time) * 1000))
                records.append([interval, event_type, action, data])
                last_time = current_time

            def normalize_position(x, y):
                return [
                    round((x - self.screen_left) / self.screen_width, 6),
                    round((y - self.screen_top) / self.screen_height, 6),
                ]

            def build_key_desc(key):
                if isinstance(key, Key):
                    vk = getattr(getattr(key, "value", None), "vk", 0)
                    return [vk if vk is not None else 0, key.name.upper()]
                if isinstance(key, KeyCode):
                    vk = key.vk if key.vk is not None else 0
                    if key.char:
                        return [vk, key.char.lower()]
                    return [vk, "NUMPAD"]
                key_char = getattr(key, "char", None)
                key_vk = getattr(key, "vk", 0)
                if key_char:
                    return [key_vk if key_vk is not None else 0, key_char.lower()]
                return [
                    key_vk if key_vk is not None else 0,
                    str(key).replace("Key.", "").upper(),
                ]

            def on_move(x, y):
                nonlocal last_move_time, last_move_position
                now = time.perf_counter()
                if (now - last_move_time) * 1000 < move_sample_ms:
                    return
                if last_move_position is not None:
                    if (
                        abs(x - last_move_position[0]) < move_min_delta
                        and abs(y - last_move_position[1]) < move_min_delta
                    ):
                        return
                rx, ry = normalize_position(x, y)
                append_record("M", "mouse move", [x, y, rx, ry])
                last_move_position = (x, y)
                last_move_time = now

            def on_click(x, y, button, pressed):
                action = ""
                if button == mouse.Button.left:
                    action = "mouse left down" if pressed else "mouse left up"
                elif button == mouse.Button.right:
                    action = "mouse right down" if pressed else "mouse right up"
                elif button == mouse.Button.middle:
                    action = "mouse middle down" if pressed else "mouse middle up"
                if action:
                    rx, ry = normalize_position(x, y)
                    append_record("M", action, [x, y, rx, ry])

            def on_scroll(x, y, dx, dy):
                append_record("M", "mouse scroll", [dx, dy])

            debounce_interval = 25
            last_key_down = {"key": None, "time": 0.0}

            def on_press(key):
                now = time.perf_counter()
                if key == end_key:
                    return False

                if (
                    key == last_key_down["key"]
                    and (now - last_key_down["time"]) * 1000 < debounce_interval
                ):
                    return

                key_desc = build_key_desc(key)
                append_record("K", "key down", key_desc)
                last_key_down["key"] = key
                last_key_down["time"] = now

            def on_release(key):
                if key == end_key:
                    return

                key_desc = build_key_desc(key)
                append_record("K", "key up", key_desc)

            mouse_listener = mouse.Listener(
                on_click=on_click, on_move=on_move, on_scroll=on_scroll
            )
            keyboard_listener = keyboard.Listener(
                on_press=on_press, on_release=on_release
            )

            mouse_listener.start()
            keyboard_listener.start()
            keyboard_listener.join()

            json_records = []
            for interval, event_type, action, data in records:
                json_record = {
                    "interval": interval,
                    "type": "keyboard" if event_type == "K" else "mouse",
                    "action": None,
                    "details": {},
                }

                if event_type == "K":
                    json_record["action"] = action.split()[-1]
                    json_record["details"] = {
                        "code": int(data[0]) if data[0] is not None else 0,
                        "name": data[1].upper()
                        if isinstance(data[1], str)
                        else str(data[1]),
                    }
                else:
                    if "move" in action:
                        json_record["action"] = "move"
                        json_record["details"] = {
                            "x": data[0],
                            "y": data[1],
                            "rx": data[2],
                            "ry": data[3],
                        }
                    elif "scroll" in action:
                        json_record["action"] = "scroll"
                        json_record["details"] = {"dx": data[0], "dy": data[1]}
                    else:
                        button = action.split()[1]
                        json_record["action"] = action.split()[-1]
                        json_record["details"] = {
                            "button": button,
                            "x": data[0],
                            "y": data[1],
                            "rx": data[2],
                            "ry": data[3],
                        }
                json_records.append(json_record)

            payload = {
                "meta": {
                    "version": 2,
                    "screen": {
                        "left": self.screen_left,
                        "top": self.screen_top,
                        "width": self.screen_width,
                        "height": self.screen_height,
                        "coordinate_system": "virtual_screen",
                    },
                },
                "records": json_records,
            }

            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)

            print("记录完毕")
        except Exception:
            success = False
            error_text = traceback.format_exc()
            print(error_text)
        finally:
            if keyboard_listener is not None:
                keyboard_listener.stop()
            if mouse_listener is not None:
                mouse_listener.stop()
            play_prompt_sound("C:\\Windows\\Media\\Windows Notify Messaging.wav")
            self.finished.emit(success, error_text, cursor_position)

class ScriptExecuteWorker(QObject):
    progress = pyqtSignal(int)
    finished = pyqtSignal(bool, str, object)

    def __init__(
        self,
        file_path,
        wait_time,
        count,
        speed,
        end_key_text,
        screen_left,
        screen_top,
        screen_width,
        screen_height,
    ):
        super().__init__()
        self.file_path = file_path
        self.wait_time = wait_time
        self.count = count
        self.speed = max(0.01, speed)
        self.end_key_text = end_key_text
        self.screen_left = int(screen_left)
        self.screen_top = int(screen_top)
        self.screen_width = max(1, int(screen_width))
        self.screen_height = max(1, int(screen_height))

    @staticmethod
    def _resolve_end_key(end_key_text):
        end_key_map = {
            "ESC": Key.esc,
            "F8": Key.f8,
            "F9": Key.f9,
            "F10": Key.f10,
            "END": Key.end,
        }
        return end_key_map.get(end_key_text, Key.esc)

    @staticmethod
    def _get_key(key_code, key_char):
        special_keys = {
            "ALT": Key.alt,
            "ALT_GR": Key.alt_gr,
            "ALT_L": Key.alt_l,
            "ALT_R": Key.alt_r,
            "BACKSPACE": Key.backspace,
            "CAPS_LOCK": Key.caps_lock,
            "CMD": Key.cmd,
            "CTRL_L": Key.ctrl_l,
            "CTRL_R": Key.ctrl_r,
            "DELETE": Key.delete,
            "DOWN": Key.down,
            "END": Key.end,
            "ENTER": Key.enter,
            "ESC": Key.esc,
            "F1": Key.f1,
            "F2": Key.f2,
            "F3": Key.f3,
            "F4": Key.f4,
            "F5": Key.f5,
            "F6": Key.f6,
            "F7": Key.f7,
            "F8": Key.f8,
            "F9": Key.f9,
            "F10": Key.f10,
            "F11": Key.f11,
            "F12": Key.f12,
            "F13": Key.f13,
            "F14": Key.f14,
            "F15": Key.f15,
            "F16": Key.f16,
            "F17": Key.f17,
            "F18": Key.f18,
            "F19": Key.f19,
            "F20": Key.f20,
            "F21": Key.f21,
            "F22": Key.f22,
            "HOME": Key.home,
            "INSERT": Key.insert,
            "LEFT": Key.left,
            "NUM_LOCK": Key.num_lock,
            "PAGE_DOWN": Key.page_down,
            "PAGE_UP": Key.page_up,
            "RIGHT": Key.right,
            "SCROLL_LOCK": Key.scroll_lock,
            "SHIFT": Key.shift,
            "SHIFT_R": Key.shift_r,
            "SPACE": Key.space,
            "TAB": Key.tab,
            "UP": Key.up,
            "PRINT_SCREEN": Key.print_screen,
            "MENU": Key.menu,
        }
        key_char = key_char or ""
        key_upper = key_char.upper()
        if key_upper in special_keys:
            return special_keys[key_upper]
        if "NUMPAD" in key_upper or key_code in range(96, 106) or key_code == 110:
            numpad_keys = {
                96: KeyCode(vk=96),
                97: KeyCode(vk=97),
                98: KeyCode(vk=98),
                99: KeyCode(vk=99),
                100: KeyCode(vk=100),
                101: KeyCode(vk=101),
                102: KeyCode(vk=102),
                103: KeyCode(vk=103),
                104: KeyCode(vk=104),
                105: KeyCode(vk=105),
                110: KeyCode(vk=110),
            }
            if key_code in numpad_keys:
                return numpad_keys[key_code]
        if len(key_char) == 1:
            return KeyCode(char=key_char)
        if key_code is not None:
            return KeyCode(vk=key_code)
        raise ValueError(f"无法识别的按键: code={key_code}, char={key_char}")

    @staticmethod
    def _screen_value(record_screen, key, default=0):
        if not isinstance(record_screen, dict):
            return default
        try:
            return int(record_screen.get(key, default))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _to_int_position(x, y):
        if x is None or y is None:
            return None, None
        try:
            return int(round(float(x))), int(round(float(y)))
        except (TypeError, ValueError):
            return None, None

    def _clamp_position(self, x, y):
        x, y = self._to_int_position(x, y)
        if x is None or y is None:
            return None, None
        right = self.screen_left + self.screen_width - 1
        bottom = self.screen_top + self.screen_height - 1
        x = max(self.screen_left, min(right, x))
        y = max(self.screen_top, min(bottom, y))
        return x, y

    def _position_in_current_bounds(self, x, y):
        x, y = self._to_int_position(x, y)
        if x is None or y is None:
            return False
        return (
            self.screen_left <= x < self.screen_left + self.screen_width
            and self.screen_top <= y < self.screen_top + self.screen_height
        )

    def _scale_position(self, x, y, record_screen):
        x, y = self._to_int_position(x, y)
        if x is None or y is None:
            return None, None
        record_left = self._screen_value(record_screen, "left", 0)
        record_top = self._screen_value(record_screen, "top", 0)
        record_width = self._screen_value(record_screen, "width", 0)
        record_height = self._screen_value(record_screen, "height", 0)
        if record_width > 0 and record_height > 0:
            x = self.screen_left + round(
                (x - record_left) * self.screen_width / record_width
            )
            y = self.screen_top + round(
                (y - record_top) * self.screen_height / record_height
            )
        return self._clamp_position(x, y)

    def _resolve_position(self, data, record_screen):
        x, y, rx, ry = data
        raw_x, raw_y = self._to_int_position(x, y)
        record_left = self._screen_value(record_screen, "left", 0)
        record_top = self._screen_value(record_screen, "top", 0)
        record_width = self._screen_value(record_screen, "width", 0)
        record_height = self._screen_value(record_screen, "height", 0)
        same_screen = (
            record_left == self.screen_left
            and record_top == self.screen_top
            and record_width == self.screen_width
            and record_height == self.screen_height
        )
        outside_record_screen = False
        if raw_x is not None and raw_y is not None and record_width > 0 and record_height > 0:
            outside_record_screen = not (
                record_left <= raw_x < record_left + record_width
                and record_top <= raw_y < record_top + record_height
            )

        if self._position_in_current_bounds(raw_x, raw_y) and (
            same_screen or outside_record_screen or rx is None or ry is None
        ):
            return raw_x, raw_y

        if rx is not None and ry is not None:
            try:
                x = self.screen_left + float(rx) * self.screen_width
                y = self.screen_top + float(ry) * self.screen_height
            except (TypeError, ValueError):
                pass
            else:
                return self._clamp_position(x, y)

        if self._position_in_current_bounds(raw_x, raw_y):
            return raw_x, raw_y
        return self._scale_position(x, y, record_screen)

    def run(self):
        listener = None
        original_pause = pyautogui.PAUSE
        stop_event = threading.Event()
        cursor_position = None
        success = True
        error_text = ""
        start_time = time.time()

        try:
            end_key = self._resolve_end_key(self.end_key_text)

            def key_listener():
                nonlocal listener

                def on_press(key):
                    try:
                        if key == end_key:
                            stop_event.set()
                            print(f"检测到 {self.end_key_text}，脚本终止中...")
                            return False
                    except Exception as e:
                        print(f"按键监听异常: {e}")

                listener = keyboard.Listener(on_press=on_press)
                listener.start()
                listener.join()

            listener_thread = threading.Thread(target=key_listener, daemon=True)
            listener_thread.start()

            play_prompt_sound("C:\\Windows\\Media\\Windows Notify Messaging.wav")
            current_position = pyautogui.position()
            cursor_position = (current_position.x, current_position.y)
            time.sleep(self.wait_time)

            mouse_controller = MouseController()
            keyboard_controller = KeyboardController()

            def wait_with_stop(milliseconds):
                delay = max(0, milliseconds) / 1000.0
                return stop_event.wait(delay)

            pyautogui.PAUSE = 0

            with open(self.file_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)

            if isinstance(raw_data, dict):
                json_records = raw_data.get("records", [])
                record_screen = raw_data.get("meta", {}).get("screen", {})
            elif isinstance(raw_data, list):
                json_records = raw_data
                record_screen = {}
            else:
                raise ValueError("脚本文件格式错误")

            records = []
            for json_record in json_records:
                event_type = json_record.get("type")
                action = json_record.get("action")
                interval = int(json_record.get("interval", 0))
                details = json_record.get("details", {})

                if event_type == "keyboard":
                    key_name = details.get("name", "")
                    key_code = details.get("code", 0)
                    try:
                        key_code = int(key_code)
                    except (TypeError, ValueError):
                        key_code = 0
                    record = [
                        interval,
                        "K",
                        f"key {action}",
                        [
                            key_code,
                            key_name.lower()
                            if isinstance(key_name, str)
                            else str(key_name),
                        ],
                    ]
                    records.append(record)
                    continue

                if event_type != "mouse":
                    continue

                if action == "move":
                    record = [
                        interval,
                        "M",
                        "mouse move",
                        [
                            details.get("x"),
                            details.get("y"),
                            details.get("rx"),
                            details.get("ry"),
                        ],
                    ]
                elif action == "scroll":
                    record = [
                        interval,
                        "M",
                        "mouse scroll",
                        [details.get("dx", 0), details.get("dy", 0)],
                    ]
                else:
                    button = details.get("button", "left")
                    record = [
                        interval,
                        "M",
                        f"mouse {button} {action}",
                        [
                            details.get("x"),
                            details.get("y"),
                            details.get("rx"),
                            details.get("ry"),
                        ],
                    ]
                records.append(record)

            for record in records:
                record[0] = int(record[0] / self.speed)

            for i in range(self.count):
                if stop_event.is_set():
                    break

                for record in records:
                    if stop_event.is_set():
                        print("脚本执行已终止。")
                        break

                    if wait_with_stop(record[0]):
                        print("脚本执行已终止。")
                        break

                    if record[1] == "M":
                        if "mouse move" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                        elif "mouse left down" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.press(Button.left)
                        elif "mouse left up" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.release(Button.left)
                        elif "mouse right down" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.press(Button.right)
                        elif "mouse right up" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.release(Button.right)
                        elif "mouse middle down" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.press(Button.middle)
                        elif "mouse middle up" in record[2]:
                            x, y = self._resolve_position(record[3], record_screen)
                            if x is None or y is None:
                                continue
                            mouse_controller.position = (x, y)
                            mouse_controller.release(Button.middle)
                        elif "mouse scroll" in record[2]:
                            dx, dy = record[3]
                            mouse_controller.scroll(dx, dy)
                    elif record[1] == "K":
                        key_code, key_char = record[3]
                        key = self._get_key(key_code, key_char)
                        if "down" in record[2]:
                            keyboard_controller.press(key)
                        elif "up" in record[2]:
                            keyboard_controller.release(key)

                self.progress.emit(i + 1)

            end_time = time.time()
            print(f"实际执行时间:{(end_time - start_time):.2f}秒")
        except Exception:
            success = False
            error_text = traceback.format_exc()
            print(error_text)
        finally:
            if listener is not None:
                listener.stop()
            pyautogui.PAUSE = original_pause
            self.finished.emit(success, error_text, cursor_position)

