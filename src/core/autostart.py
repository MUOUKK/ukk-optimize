# -*- coding: utf-8 -*-
"""UKK 优化自身开机自启：写/删当前用户 Run 注册表键"""
import os
import sys
import winreg

from core.utils import reg_get, reg_set

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "UKK优化"


def _launch_command():
    """返回开机自启要执行的命令行。

    打包运行（PyInstaller）时直接指向 exe；开发运行指向 python.exe + 入口脚本。
    """
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    script = os.path.abspath(sys.argv[0]) if (sys.argv and sys.argv[0]) else ""
    return f'"{sys.executable}" "{script}"'


def is_enabled():
    """当前是否已登记开机自启"""
    return reg_get(winreg.HKEY_CURRENT_USER, RUN_KEY, VALUE_NAME) is not None


def set_enabled(enable):
    """开启 / 关闭 UKK 自身开机自启，返回 (成功?, 信息)"""
    if enable:
        ok, msg = reg_set(winreg.HKEY_CURRENT_USER, RUN_KEY, VALUE_NAME,
                          _launch_command(), vtype=winreg.REG_SZ)
        return ok, ("已开启开机自启" if ok else f"开启失败：{msg}")

    # 关闭：直接删除该值；值不存在视为已关闭
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.DeleteValue(k, VALUE_NAME)
        return True, "已关闭开机自启"
    except FileNotFoundError:
        return True, "已关闭开机自启（原本未开启）"
    except OSError as e:
        return False, str(e)