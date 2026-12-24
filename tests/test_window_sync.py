"""同步器只向测试替身或本进程的隐藏窗口投递点击。"""

import os
import unittest
from dataclasses import replace
from unittest.mock import call, patch

import win32api
import win32con as wc
import win32gui
import win32process
from pynput import mouse

from fuchen_app import window_sync as sync


def window(hwnd):
    return sync.Window(hwnd, 20, 21, "Test", "测试", "demo.exe", (800, 600))


class SyncTests(unittest.TestCase):
    def test_coordinate_modes(self):
        source, target = (1920, 1080), (1280, 720)
        self.assertEqual(sync.map_point((960, 540), source, target, True), (640, 360))
        self.assertEqual(sync.map_point((1919, 1079), source, target, True), (1279, 719))
        self.assertEqual(sync.map_point((920, 540), source, target, False), (920, 540))
        self.assertIsNone(sync.map_point((1600, 540), source, target, False))
        self.assertIsNone(sync.map_point((-1, 0), source, target, True))
        self.assertIsNone(sync.map_point((1, 2), source, (0, 30), True))
        self.assertEqual(sync.pack_point((-1, -2)), 0xFFFEFFFF)

    def test_source_must_be_foreground_and_hit_and_real(self):
        worker = sync.SyncWorker(window(10), [window(11)], ["left", "wheel"])
        with patch.object(sync, "gui") as gui:
            gui.GetForegroundWindow.return_value = 12
            worker.click(2, 4, mouse.Button.left, True)
            gui.GetForegroundWindow.return_value = 10
            gui.WindowFromPoint.return_value = 40
            gui.GetAncestor.return_value = 12
            worker.click(2, 4, mouse.Button.left, True)
            gui.GetAncestor.return_value = 10
            gui.GetClientRect.return_value = (0, 0, 800, 600)
            gui.ScreenToClient.return_value = (-1, -1)
            worker.click(2, 4, mouse.Button.left, True)
            gui.ScreenToClient.return_value = (20, 10)
            worker.click(2, 4, mouse.Button.left, True, injected=True)
            worker.click(2, 4, mouse.Button.right, True)
            worker.scroll(2, 4, 0, 1, injected=True)
            worker.paused.set()
            worker.click(2, 4, mouse.Button.left, True)
            self.assertTrue(worker.events.empty())
            worker.paused.clear()
            worker.click(2, 4, mouse.Button.left, True)
            worker.scroll(2, 4, 0, -1)
            self.assertEqual(worker.events.get_nowait()[1:], ("left", True, (20, 10), (800, 600)))
            self.assertEqual(worker.events.get_nowait()[1:3], ("vertical", -1))
            gui.PostMessage.assert_not_called()

    def test_reused_handle_and_transient_errors(self):
        receiver = sync.Receiver(window(11), False, False)
        with patch.object(sync, "gui") as gui, patch.object(sync, "win32process") as proc:
            gui.GetClassName.return_value = "Test"
            gui.IsIconic.return_value = True
            proc.GetWindowThreadProcessId.return_value = (21, 20)
            receiver.send("left", True, (4, 5), (800, 600))
            gui.IsIconic.return_value = False
            gui.GetClientRect.return_value = (0, 0, 500, 500)
            receiver.send("left", True, (501, 10), (800, 600))
            gui.PostMessage.assert_not_called()
            gui.PostMessage.side_effect = PermissionError("拒绝访问")
            receiver.send("left", True, (4, 5), (800, 600))
            receiver.release_all()
            self.assertEqual((receiver.sent, receiver.errors), (0, 3))
            self.assertFalse(receiver.held)
            proc.GetWindowThreadProcessId.return_value = (21, 55)
            receiver.send("left", True, (4, 5), (800, 600))
            self.assertTrue(receiver.closed)
            gui.PostMessage.assert_called_once()

    def test_multiple_buttons_and_wheel_screen_point(self):
        receiver = sync.Receiver(window(11), True, False)
        with patch.object(sync, "gui") as gui, patch.object(sync.Window, "valid", return_value=True):
            gui.GetClientRect.return_value = (0, 0, 400, 300)
            gui.IsIconic.return_value = False
            gui.ClientToScreen.return_value = (-20, 500)
            for key in ("left", "right", "middle"):
                receiver.send(key, True, (400, 300), (800, 600))
            receiver.send("vertical", -1, (400, 300), (800, 600))
            receiver.release_all()
            receiver.release("left")
            pos = sync.pack_point((200, 150))
            self.assertEqual(gui.PostMessage.call_args_list, [
                call(11, wc.WM_LBUTTONDOWN, 1, pos),
                call(11, wc.WM_RBUTTONDOWN, 3, pos),
                call(11, wc.WM_MBUTTONDOWN, 19, pos),
                call(11, wc.WM_MOUSEWHEEL, (0xFF88 << 16) | 19, sync.pack_point((-20, 500))),
                call(11, wc.WM_LBUTTONUP, 18, pos),
                call(11, wc.WM_RBUTTONUP, 16, pos),
                call(11, wc.WM_MBUTTONUP, 0, pos),
            ])

    def test_native_child_receives_paired_messages_without_moving_cursor(self):
        # 真实 HWND 和消息泵，不显示窗口，不调用系统输入或安装全局监听。
        events = []

        def proc(hwnd, msg, wparam, lparam):
            if msg in (wc.WM_LBUTTONDOWN, wc.WM_LBUTTONUP, wc.WM_MOUSEWHEEL):
                events.append((hwnd, msg, wparam, lparam))
                return 0
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        cls = win32gui.WNDCLASS()
        cls.hInstance = win32api.GetModuleHandle(None)
        cls.lpszClassName = "FuchenTestReceiver"
        cls.lpfnWndProc = proc
        atom = win32gui.RegisterClass(cls)
        self.addCleanup(win32gui.UnregisterClass, cls.lpszClassName, cls.hInstance)
        hwnd = win32gui.CreateWindowEx(
            0, atom, "", wc.WS_POPUP, 20, 20, 400, 300, 0, 0, cls.hInstance, None
        )
        self.addCleanup(win32gui.DestroyWindow, hwnd)
        child = win32gui.CreateWindowEx(
            0, atom, "", wc.WS_CHILD | wc.WS_VISIBLE, 50, 10, 300, 200, hwnd, 0, cls.hInstance, None
        )
        tid, pid = win32process.GetWindowThreadProcessId(hwnd)
        self.assertEqual(pid, os.getpid())
        ref = replace(window(hwnd), pid=pid, tid=tid, kind=cls.lpszClassName)
        receiver = sync.Receiver(ref, True, True)
        with patch.object(sync.gui, "IsWindowVisible", return_value=True):
            self.assertIsNone(sync.describe_window(child))  # 排除本进程
            receiver.send("left", True, (400, 300), (800, 600))
            receiver.release_all()
            receiver.send("vertical", -1, (400, 300), (800, 600))
        win32gui.PumpWaitingMessages()
        self.assertEqual((receiver.sent, receiver.errors), (3, 0))
        wheel_point = win32gui.ClientToScreen(hwnd, (200, 150))
        self.assertEqual(events, [
            (child, wc.WM_LBUTTONDOWN, 1, sync.pack_point((150, 140))),
            (child, wc.WM_LBUTTONUP, 0, sync.pack_point((150, 140))),
            (child, wc.WM_MOUSEWHEEL, 0xFF88 << 16, sync.pack_point(wheel_point)),
        ])
