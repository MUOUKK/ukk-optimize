# -*- coding: utf-8 -*-
"""公共工具：管理员权限、命令执行、路径大小计算、日志队列"""
import ctypes
import os
import subprocess
import sys
import threading
import queue
import shutil
import winreg

IS_ADMIN = None
LOG_QUEUE = queue.Queue()


def is_admin() -> bool:
    """当前进程是否具有管理员权限"""
    global IS_ADMIN
    if IS_ADMIN is None:
        try:
            IS_ADMIN = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            IS_ADMIN = False
    return IS_ADMIN


def relaunch_as_admin() -> bool:
    """以管理员身份重启自身（UAC 提权），成功则终止当前进程"""
    try:
        # 只传 argv[1:]（跳过 exe 路径本身），避免把 exe 路径当参数传给自己
        params = " ".join(f'"{a}"' for a in sys.argv[1:])
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, params, None, 1)
        if ret > 32:  # ShellExecute 成功
            os._exit(0)
        return False
    except Exception:
        return False


def log(msg: str, level: str = "INFO"):
    """线程安全写日志到队列，由 GUI 线程消费"""
    LOG_QUEUE.put((level, str(msg)))
    try:
        sys.stdout.write(f"[{level}] {msg}\n")
    except Exception:
        pass


def _decode_output(b) -> str:
    """智能解码命令输出：优先 UTF-8，失败回退 GBK（中文 Windows 控制台默认 GBK）"""
    if isinstance(b, str):
        return b
    for enc in ("utf-8", "gbk"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("gbk", errors="replace")


def _windows_split(cmd):
    """按 Windows 命令行规则把命令字符串拆成参数列表（去掉引号、保留反斜杠）。

    shell=True 只能隐藏 cmd.exe 自身，无法可靠隐藏其再启动的控制台子程序
    （powercfg/sc/net/taskkill 等），导致 GUI 程序执行时逐个闪黑框。
    故凡是不含 shell 操作符的命令都拆成列表、以 shell=False 直跑，让
    CREATE_NO_WINDOW 直接作用于目标进程；遇到 ``&&``/``|`` 等返回 None，
    由调用方回退 shell=True（此类命令极少，如重启资源管理器）。
    """
    if any(ch in cmd for ch in "&|<>^"):
        return None
    args, cur, in_quote = [], [], False
    for ch in cmd:
        if ch == '"':
            in_quote = not in_quote
        elif ch in " \t" and not in_quote:
            if cur:
                args.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
    if in_quote:                # 引号不配对，交给 shell 兜底
        return None
    if cur:
        args.append("".join(cur))
    return args or None


def run_cmd(cmd, timeout=30, capture=True):
    """执行系统命令，返回 (成功?, 输出文本)。隐藏黑窗口。"""
    def _inner():
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        try:
            argv = _windows_split(cmd)
            use_shell = argv is None
            p = subprocess.run(
                cmd if use_shell else argv,
                shell=use_shell, capture_output=capture, timeout=timeout,
                creationflags=flags)
            if not capture:
                return p.returncode == 0, ""
            out = _decode_output(p.stdout or b"") + _decode_output(p.stderr or b"")
            return p.returncode == 0, out.strip()
        except Exception as e:
            return False, str(e)
    return _with_hard_timeout(_inner, timeout)


def run_ps(script: str, timeout=60):
    """执行 PowerShell 脚本片段（强制 UTF-8 输出，避免中文乱码）"""
    script = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + script
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]

    def _inner():
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                               creationflags=flags)
            out = _decode_output(p.stdout or b"") + _decode_output(p.stderr or b"")
            return p.returncode == 0, out.strip()
        except Exception as e:
            return False, str(e)
    return _with_hard_timeout(_inner, timeout)


def _with_hard_timeout(fn, timeout):
    """兜底超时：subprocess.run 的 timeout 到期杀掉父进程后，仍会无限等待
    管道 EOF（孙进程继承输出句柄时不退出），此处在工作线程执行并限时 join，
    保证调用方永远不会被挂死。"""
    box = {}

    def _run():
        box["ret"] = fn()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(timeout + 10)
    if t.is_alive():
        return False, "命令执行超时（已放弃等待）"
    return box.get("ret", (False, ""))


def fmt_size(n) -> str:
    """字节数转可读字符串"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def dir_size(path: str) -> int:
    """计算目录/文件总大小（字节），出错返回 0"""
    total = 0
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    for root, _dirs, files in os.walk(path, onerror=lambda e: None):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def safe_delete(path: str) -> int:
    """安全删除文件/目录（跳过被占用项），返回删除的条目数。

    目录删除优先走 Windows 原生 rd 命令（比逐文件 Python 删除快 5-20 倍，
    占用中的文件会被系统跳过但其余照删），删除后重建目录本体保持原语义；
    仅在原生命令超时时回退到 Python 逐项删除。"""
    if os.path.isfile(path):
        try:
            os.remove(path)
            return 1
        except OSError:
            return 0
    if os.path.isdir(path):
        try:
            count = sum(1 for _ in os.scandir(path))
        except OSError:
            count = 0
        if count == 0:
            return 0
        # rd /s /q 删整个目录，随后 mkdir 立即重建空目录（原语义：只清子项）
        ok, out = run_cmd(f'rd /s /q "{path}" 2>nul & mkdir "{path}"', timeout=90)
        if not ok and "超时" in out:
            # 原生命令挂死才回退：Python 逐项删除
            deleted = 0
            for entry in os.scandir(path):
                try:
                    if entry.is_dir(follow_symlinks=False):
                        shutil.rmtree(entry.path, ignore_errors=True)
                    else:
                        os.remove(entry.path)
                    deleted += 1
                except OSError:
                    continue
            return deleted
        return count
    return 0


def reg_set(root, subkey, name, value, vtype=winreg.REG_DWORD):
    """写注册表（自动创建键），返回 (成功?, 信息)"""
    try:
        with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.SetValueEx(k, name, 0, vtype, value)
        return True, "OK"
    except OSError as e:
        return False, str(e)


def reg_get(root, subkey, name):
    """读注册表值，失败返回 None"""
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            val, _ = winreg.QueryValueEx(k, name)
            return val
    except OSError:
        return None


def threaded(fn):
    """装饰器：在后台线程执行，避免阻塞 GUI"""
    def wrapper(*args, **kwargs):
        t = threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True)
        t.start()
        return t
    return wrapper


def app_root() -> str:
    """程序根目录。

    打包运行时（PyInstaller）为 exe 所在目录；
    开发直接运行时为项目根目录。
    用于定位 backup/、tools/ 等与程序同级的可写目录。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
