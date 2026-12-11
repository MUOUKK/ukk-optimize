# -*- coding: utf-8 -*-
"""定时自动清理：通过 Windows 计划任务（schtasks）定期执行垃圾清理

计划任务以当前用户身份、每日 02:00 运行 UKK 优化的无界面自动清理
（`python main.py --auto-clean`，见 src/main.py 中的 run_auto_clean）。
"""
import os
import subprocess
import sys

TASK_NAME = "UKK优化定时清理"
FREQ = "DAILY"       # 每日
START_TIME = "02:00"


def _decode(b):
    if isinstance(b, str):
        return b
    for enc in ("utf-8", "gbk"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("gbk", errors="replace")


def _run(args, timeout=30):
    """以列表参数执行（不经过 shell），避免嵌套引号的转义问题"""
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout,
                           creationflags=flags)
        out = _decode(p.stdout or b"") + _decode(p.stderr or b"")
        return p.returncode == 0, out.strip()
    except Exception as e:
        return False, str(e)


def _launch_command():
    """返回定时任务要执行的命令行（UKK 优化无界面自动清理）"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --auto-clean'
    script = os.path.abspath(sys.argv[0]) if (sys.argv and sys.argv[0]) else ""
    return f'"{sys.executable}" "{script}" --auto-clean'


def is_enabled():
    """当前是否已登记定时清理计划任务"""
    ok, _ = _run(["schtasks", "/Query", "/TN", TASK_NAME], timeout=20)
    return ok


def set_enabled(enable):
    """开启 / 关闭定时自动清理，返回 (成功?, 信息)"""
    if enable:
        ok, msg = _create()
        return ok, ("已开启定时自动清理" if ok else f"开启失败：{msg}")
    ok, msg = _delete()
    return ok, ("已关闭定时自动清理" if ok else f"关闭失败：{msg}")


def _create():
    tr = _launch_command()
    args = ["schtasks", "/Create", "/F", "/TN", TASK_NAME,
            "/SC", FREQ, "/ST", START_TIME, "/TR", tr]
    ok, out = _run(args, timeout=30)
    if ok:
        return True, ""
    return False, out or "schtasks 创建失败"


def _delete():
    ok, out = _run(["schtasks", "/Delete", "/F", "/TN", TASK_NAME], timeout=30)
    if ok:
        return True, ""
    # 计划任务不存在视为已关闭
    low = out.lower()
    if "找不到" in out or "cannot find" in low or "not find" in low:
        return True, ""
    return False, out or "schtasks 删除失败"