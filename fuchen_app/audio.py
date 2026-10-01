# -*- coding: utf-8 -*-
"""Prompt and warning sound helpers."""

from .dependencies import *
from .threading_utils import MyThread

Sound = True

def play_prompt_sound(file_path):
    global Sound
    try:
        if Sound:
            MyThread(playsound, file_path)
            # winsound.PlaySound(file_path, winsound.SND_FILENAME)
    except Exception as e:
        logging.exception(
            str(time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime()))
            + "错误:"
            + str(e)
        )


def play_warning_sound():
    # 设置警告音频文件路径
    try:
        sound_file = "C:\\Windows\\Media\\Windows Foreground.wav"
        winsound.PlaySound(sound_file, winsound.SND_FILENAME)
    except Exception as e:
        logging.exception(
            str(time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime()))
            + "错误:"
            + str(e)
        )

