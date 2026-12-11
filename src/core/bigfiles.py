# -*- coding: utf-8 -*-
"""大文件管理：枚举固定磁盘、扫描占用空间大的文件，支持逐项删除释放空间"""
import os
import ctypes
from core.utils import fmt_size


def list_drives():
    """枚举本机固定磁盘，返回 [(盘符, 总字节, 可用字节)]。

    仅返回 DRIVE_FIXED（本地固定磁盘），跳过光驱/网络盘/可移动盘。
    """
    try:
        k32 = ctypes.windll.kernel32
        bitmask = k32.GetLogicalDrives()
    except Exception:
        return []
    drives = []
    for i in range(26):
        if not (bitmask & (1 << i)):
            continue
        letter = chr(65 + i)
        root = f"{letter}:\\"
        try:
            typ = k32.GetDriveTypeW(root)
        except Exception:
            typ = 0
        if typ != 3:                        # DRIVE_FIXED
            continue
        total = free = 0
        try:
            free_avail = ctypes.c_ulonglong()
            total_bytes = ctypes.c_ulonglong()
            free_total = ctypes.c_ulonglong()
            k32.GetDiskFreeSpaceExW(root, ctypes.byref(free_avail),
                                    ctypes.byref(total_bytes),
                                    ctypes.byref(free_total))
            total = total_bytes.value
            free = free_avail.value
        except Exception:
            pass
        drives.append((letter, total, free))
    return drives


def scan(root, top_n=200, min_size=0, should_cancel=None, on_progress=None):
    """扫描目录下所有文件，按大小降序返回 [(绝对路径, 字节数)]。

    逐文件 stat 过滤（跳过无权限/被占用目录），只保留 >= min_size 的项。
    对整盘遍历可能耗时较长，务必在后台线程调用。

    可选参数：
      should_cancel：每处理 N 个文件询问一次，返回 True 即中止并返回部分结果。
      on_progress(count)：每 500 个文件回调一次已遍历的文件数。
    """
    items = []
    if not root or not os.path.isdir(root):
        return items
    count = 0
    for dirpath, _dirs, files in os.walk(root, onerror=lambda e: None):
        for f in files:
            fp = os.path.join(dirpath, f)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if st.st_size >= min_size:
                items.append((fp, st.st_size))
            count += 1
            if should_cancel and count % 500 == 0 and should_cancel():
                return items
            if on_progress and count % 500 == 0:
                on_progress(count)
    items.sort(key=lambda x: x[1], reverse=True)
    return items[:top_n]


def delete_file(path):
    """删除单个文件（普通删除，绕过回收站风险由调用方确认），返回 (成功?, 信息)"""
    try:
        os.remove(path)
        return True, "已删除"
    except OSError as e:
        return False, str(e)