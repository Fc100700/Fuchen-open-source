# -*- coding: utf-8 -*-
"""Shared imports for the Fuchen desktop client."""

import time


t0 = time.perf_counter()
import logging
import os, sys, json, re, time, random, string, shutil, platform, threading, traceback
import psutil
import socket, ssl
import struct
import webbrowser
import keyboard as keys
import pyautogui
import requests
import win32com.client
import win32gui, win32api, win32con
import win32clipboard as w
import winsound
import ctypes
from ctypes import wintypes
import subprocess
import pygetwindow as gw
import function
import SundryUI, SocketThread, new_mainpage  #
from SocketThread import socket_information

# 使用新的登录窗口类
import login_window

try:
    import op  # 计数文件
except:
    pass
from playsound3 import playsound
from PIL import Image, ImageFilter
from pypinyin import pinyin, Style  #
from collections import deque
from datetime import datetime, date
from pynput import mouse, keyboard
from pynput.keyboard import Key, Controller as KeyboardController, KeyCode
from pynput.mouse import Button, Controller as MouseController
from PyQt5.QtCore import Qt, QTimer, QUrl, QTranslator, pyqtSignal, QObject, QThread
from PyQt5.QtGui import (
    QColor,
    QIcon,
    QPixmap,
    QKeySequence,
    QDesktopServices,
    QPalette,
    QBrush,
    QImage,
)
from PyQt5.QtWidgets import (
    QApplication,
    QMessageBox,
    QFileDialog,
    QLabel,
    QShortcut,
    QDialog,
    QGraphicsOpacityEffect,
    QInputDialog,
    QFrame,
    QSizePolicy,
)
from PyQt5 import QtCore, QtGui

print("导入库耗时:", time.perf_counter() - t0)
logging.basicConfig(filename="INFOR.log", level=logging.ERROR)

