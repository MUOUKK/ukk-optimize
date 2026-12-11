# -*- coding: utf-8 -*-
"""文件粉碎：多轮覆写后删除文件，尽力使其不可恢复。

采用类 DoD 5220.22-M 的三轮覆写（0x00 / 0xFF / 0xAA），覆写后
重命名为随机短名再删除。注意 SSD 磨损均衡下覆写无法保证物理擦除，
此处提供的是"尽力而为"的常规粉碎。
"""
import os

PATTERNS = (b"\x00", b"\xFF", b"\xAA")


def shred_file(path, passes=3):
    """对单个文件做多轮覆写后删除。返回 (成功?, 信息)"""
    if not os.path.isfile(path):
        return False, "文件不存在"
    try:
        size = os.path.getsize(path)
        if size == 0:
            os.remove(path)
            return True, "已删除（空文件）"
        # 逐轮覆写，整文件覆盖
        with open(path, "r+b", buffering=0) as f:
            for i in range(min(passes, len(PATTERNS))):
                f.seek(0)
                chunk = PATTERNS[i] * 65536
                remaining = size
                while remaining > 0:
                    n = min(len(chunk), remaining)
                    f.write(chunk[:n])
                    remaining -= n
            f.flush()
            os.fsync(f.fileno())
        # 重命名为随机短名，切断文件名与内容的关联
        try:
            dirn = os.path.dirname(path)
            tmp = os.path.join(dirn, ".sk" + os.urandom(4).hex())
            os.rename(path, tmp)
            path = tmp
        except OSError:
            pass
        os.remove(path)
        return True, "已粉碎删除"
    except OSError as e:
        return False, str(e)


def shred_files(paths, passes=3):
    """批量粉碎，返回 (成功数, 失败数)"""
    ok = fail = 0
    for p in paths:
        good, _msg = shred_file(p, passes)
        if good:
            ok += 1
        else:
            fail += 1
    return ok, fail