# -*- coding: utf-8 -*-
"""垃圾清理模块：临时文件、缓存、回收站、系统日志等（安全清理）"""
import os
import glob
import datetime
import subprocess
from core.utils import log, run_cmd, run_ps, dir_size, safe_delete, fmt_size

HOMEDIR = os.environ.get("USERPROFILE", os.path.expanduser("~"))
LOCALAPP = os.environ.get("LOCALAPPDATA", os.path.join(HOMEDIR, "AppData", "Local"))
APPDATA = os.environ.get("APPDATA", os.path.join(HOMEDIR, "AppData", "Roaming"))
PROGDATA = os.environ.get("PROGRAMDATA", r"C:\ProgramData")


def _scan(paths):
    """汇总一组路径总大小"""
    return sum(dir_size(p) for p in paths if os.path.exists(p))


def _scan_glob(patterns):
    """按通配符汇总文件大小"""
    return sum(dir_size(f) for pat in patterns for f in glob.glob(pat) if os.path.isfile(f))


def _list_top_files(paths, top_n=5):
    """枚举一组路径下文件，按大小降序返回前 N 个 [(name, size_bytes, mtime_str)]"""
    items = []
    for p in paths:
        if not os.path.exists(p):
            continue
        if os.path.isfile(p):
            try:
                st = os.stat(p)
                items.append((p, st.st_size, _fmt_mtime(st.st_mtime)))
            except OSError:
                pass
        else:
            try:
                for root, _dirs, files in os.walk(p):
                    for f in files:
                        fp = os.path.join(root, f)
                        try:
                            st = os.stat(fp)
                            items.append((fp, st.st_size, _fmt_mtime(st.st_mtime)))
                        except OSError:
                            pass
            except OSError:
                pass
    items.sort(key=lambda x: x[1], reverse=True)
    return items[:top_n]


def _count_files(paths):
    """统计一组路径下文件总数"""
    n = 0
    for p in paths:
        if not os.path.exists(p):
            continue
        if os.path.isfile(p):
            n += 1
        else:
            try:
                for _root, _dirs, files in os.walk(p):
                    n += len(files)
            except OSError:
                pass
    return n


def _fmt_mtime(ts):
    """格式化为 YYYY-MM-DD HH:MM"""
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _clean_dir_children(paths):
    """删除目录下所有子项（保留目录本身），返回删除条数"""
    total = 0
    for p in paths:
        if os.path.exists(p):
            total += safe_delete(p)
    return total


def _clean_files(patterns):
    """按通配符删除文件，返回删除条数"""
    total = 0
    for pat in patterns:
        for f in glob.glob(pat):
            total += safe_delete(f)
    return total


# ==================== 各清理项实现 ====================

# ---------- 1. 用户临时文件 ----------
def _user_temp_path():
    return os.environ.get("TEMP", os.path.join(LOCALAPP, "Temp"))

def scan_user_temp():
    return _scan([_user_temp_path()])

def scan_user_temp_detail():
    p = _user_temp_path()
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_user_temp():
    p = _user_temp_path()
    n = safe_delete(p)
    return f"已清理用户临时文件 {n} 项"


# ---------- 2. 系统临时文件 ----------
def scan_sys_temp():
    return _scan([r"C:\Windows\Temp"])

def scan_sys_temp_detail():
    p = r"C:\Windows\Temp"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_sys_temp():
    n = safe_delete(r"C:\Windows\Temp")
    return f"已清理系统临时文件 {n} 项"


# ---------- 3. Windows Update 缓存 ----------
def scan_wu_cache():
    return _scan([r"C:\Windows\SoftwareDistribution\Download"])

def scan_wu_cache_detail():
    p = r"C:\Windows\SoftwareDistribution\Download"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_wu_cache():
    run_cmd("net stop wuauserv")
    n = safe_delete(r"C:\Windows\SoftwareDistribution\Download")
    run_cmd("net start wuauserv")
    return f"已清理更新缓存 {n} 项（更新服务已重启）"


# ---------- 4. 回收站 ----------
def scan_recyclebin():
    """返回回收站所有项的总字节数（通过 PowerShell 枚举 C:/$Recycle.Bin 真实文件）"""
    return _recyclebin_size_and_items()[0]

def scan_recyclebin_detail():
    """回收站详情：文件总数 + 前 5 大文件/文件夹 + 真实磁盘路径列表"""
    total, items = _recyclebin_size_and_items()
    items.sort(key=lambda x: x[1], reverse=True)
    top = items[:5]
    paths = list({x[0] for x in items})
    return len(items), top, paths

def _recyclebin_size_and_items():
    """枚举 C:/$Recycle.Bin 真实文件（绕过 SHEmptyRecycleBin API 的体积只读）"""
    items = []
    try:
        rb_root = r"C:\$Recycle.Bin"
        if not os.path.isdir(rb_root):
            return 0, items
        for sid_dir in os.listdir(rb_root):
            full = os.path.join(rb_root, sid_dir)
            if not os.path.isdir(full):
                continue
            for f in os.listdir(full):
                fp = os.path.join(full, f)
                try:
                    if os.path.isfile(fp):
                        st = os.stat(fp)
                        # 文件名格式：$I 原文件信息，$R 真实内容。真实内容 $R* 是清理对象
                        if f.startswith("$R"):
                            original_name = f[2:]  # 截掉 $R 前缀作为粗略展示
                            items.append((fp, st.st_size, _fmt_mtime(st.st_mtime)))
                except OSError:
                    pass
                try:
                    if os.path.isdir(fp):
                        size = 0
                        for r, _d, fs in os.walk(fp):
                            for ff in fs:
                                try:
                                    size += os.path.getsize(os.path.join(r, ff))
                                except OSError:
                                    pass
                        if size > 0:
                            items.append((fp, size, _fmt_mtime(os.path.getmtime(fp))))
                except OSError:
                    pass
    except Exception as e:
        log(f"枚举回收站失败: {e}", "WARN")
    return sum(x[1] for x in items), items


def clean_recyclebin():
    """清空所有驱动器回收站：交给独立 PowerShell 进程后台执行，立即返回。

    SHEmptyRecycleBin 若在本进程调用，大回收站（上百万小文件）会在本进程
    同步枚举+删除数分钟，界面卡住且内存吃到 GB 级；独立子进程执行则
    主程序保持轻量、界面流畅，删除在后台完成。"""
    try:
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden",
             "-Command", "Clear-RecycleBin -Force -ErrorAction SilentlyContinue"],
            creationflags=flags)
        return "回收站已提交清空（后台删除中）"
    except Exception as e:
        return f"回收站清理失败: {e}"


# ---------- 5. 缩略图/图标缓存 ----------
def _thumb_paths():
    base = os.path.join(LOCALAPP, r"Microsoft\Windows\Explorer")
    return [os.path.join(base, "thumbcache_*.db"),
            os.path.join(base, "iconcache_*.db")], base

def scan_thumbs():
    pats, _base = _thumb_paths()
    return _scan_glob(pats)

def scan_thumbs_detail():
    pats, base = _thumb_paths()
    files = []
    for pat in pats:
        files.extend(glob.glob(pat))
    return len(files), _list_top_files(files, 5), [base]

def clean_thumbs():
    pats, _base = _thumb_paths()
    run_cmd("taskkill /f /im explorer.exe")
    n = _clean_files(pats)
    run_cmd("start explorer.exe")
    return f"已清理缩略图/图标缓存 {n} 项（资源管理器已重启）"


# ---------- 6. DNS 缓存 ----------
def scan_dns_cache():
    return 0

def scan_dns_cache_detail():
    return 0, [], []

def clean_dns_cache():
    ok, _ = run_cmd("ipconfig /flushdns")
    return "DNS 解析缓存已刷新" if ok else "DNS 缓存刷新失败"


# ---------- 7. Windows.old ----------
def scan_windows_old():
    return _scan([r"C:\Windows.old"])

def scan_windows_old_detail():
    p = r"C:\Windows.old"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_windows_old():
    p = r"C:\Windows.old"
    if not os.path.exists(p):
        return "未发现 Windows.old，跳过"
    ok, _ = run_cmd(f'rd /s /q "{p}"')
    if not ok or os.path.exists(p):
        run_ps("Start-Process cleanmgr -ArgumentList '/d C:' -WindowStyle Hidden")
        return "已调用系统磁盘清理处理 Windows.old"
    return "Windows.old 已删除"


# ---------- 8. 系统日志 ----------
def _log_patterns():
    return [r"C:\Windows\*.log", r"C:\Windows\Logs\CBS\*.log",
            r"C:\Windows\Logs\DISM\*.log", r"C:\Windows\Panther\*.log",
            r"C:\Windows\Logs\WindowsUpdate\*.log", r"C:\Windows\debug\*.log"]

def scan_logs():
    return _scan_glob(_log_patterns())

def scan_logs_detail():
    pats = _log_patterns()
    files = []
    for pat in pats:
        files.extend(glob.glob(pat))
    return len(files), _list_top_files(files, 5), [r"C:\Windows\Logs", r"C:\Windows\debug"]

def clean_logs():
    n = _clean_files(_log_patterns())
    return f"已清理系统日志 {n} 个文件"


# ---------- 9. 浏览器缓存（多浏览器多配置文件） ----------
def _browser_paths():
    """返回 [(浏览器名, Profile 列表, 缓存子目录)]"""
    out = []
    for base, name in [(os.path.join(LOCALAPP, r"Google\Chrome\User Data"), "Chrome"),
                       (os.path.join(LOCALAPP, r"Microsoft\Edge\User Data"), "Edge")]:
        if os.path.isdir(base):
            profiles = [d for d in os.listdir(base) if d.startswith("Profile") or d == "Default"]
            out.append((name, base, profiles, ["Cache", "Code Cache"]))
    ff = os.path.join(LOCALAPP, r"Mozilla\Firefox\Profiles")
    if os.path.isdir(ff):
        out.append(("Firefox", ff, os.listdir(ff), ["cache2"]))
    return out

def _browser_cache_paths():
    paths = []
    for name, base, profiles, subs in _browser_paths():
        for prof in profiles:
            for s in subs:
                paths.append(os.path.join(base, prof, s))
    return paths

def scan_browser():
    return _scan(_browser_cache_paths())

def scan_browser_detail():
    paths = _browser_cache_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_browser():
    n = 0
    for p in _browser_cache_paths():
        n += safe_delete(p)
    return f"已清理浏览器缓存 {n} 项（建议先关闭浏览器）"


# ---------- 10. 预读取文件 ----------
def scan_prefetch():
    return _scan_glob([r"C:\Windows\Prefetch\*.pf"])

def scan_prefetch_detail():
    p = r"C:\Windows\Prefetch"
    files = glob.glob(r"C:\Windows\Prefetch\*.pf")
    return len(files), _list_top_files(files, 5), [p]

def clean_prefetch():
    n = _clean_files([r"C:\Windows\Prefetch\*.pf"])
    return f"已清理预读取文件 {n} 个"


# ---------- 11. 内存转储文件 ----------
def _memdump_patterns():
    return [r"C:\Windows\Memory.dmp", r"C:\Windows\Minidump\*.dmp"]

def scan_memdump():
    return _scan_glob(_memdump_patterns())

def scan_memdump_detail():
    pats = _memdump_patterns()
    files = []
    for pat in pats:
        files.extend(glob.glob(pat))
    return len(files), _list_top_files(files, 5), [r"C:\Windows\Minidump", r"C:\Windows"]

def clean_memdump():
    n = _clean_files(_memdump_patterns())
    return f"已清理内存转储文件 {n} 个"


# ---------- 12. Windows 错误报告 ----------
def _wer_paths():
    return [os.path.join(PROGDATA, r"Microsoft\Windows\WER"),
            os.path.join(LOCALAPP, r"Microsoft\Windows\WER")]

def scan_wer():
    return _scan(_wer_paths())

def scan_wer_detail():
    paths = _wer_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_wer():
    n = _clean_dir_children(_wer_paths())
    return f"已清理 Windows 错误报告 {n} 项"


# ---------- 13. 传递优化缓存 ----------
def scan_delivery_opt():
    return _scan([r"C:\Windows\SoftwareDistribution\DeliveryOptimization"])

def scan_delivery_opt_detail():
    p = r"C:\Windows\SoftwareDistribution\DeliveryOptimization"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_delivery_opt():
    n = safe_delete(r"C:\Windows\SoftwareDistribution\DeliveryOptimization")
    return f"已清理传递优化缓存 {n} 项"


# ---------- 14. 字体缓存 ----------
def scan_font_cache():
    return _scan([r"C:\Windows\ServiceProfiles\LocalService\AppData\Local\FontCache"])

def scan_font_cache_detail():
    p = r"C:\Windows\ServiceProfiles\LocalService\AppData\Local\FontCache"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_font_cache():
    run_cmd("net stop FontCache")
    run_cmd("net stop FontCache3.0.0.0")
    n = safe_delete(r"C:\Windows\ServiceProfiles\LocalService\AppData\Local\FontCache")
    run_cmd("net start FontCache")
    run_cmd("net start FontCache3.0.0.0")
    return f"已清理字体缓存 {n} 项（字体缓存服务已重启）"


# ---------- 15. 系统升级临时文件 ----------
def _upgrade_paths():
    return [r"C:\$WINDOWS.~BT", r"C:\$WINDOWS.~WS", r"C:\$GetCurrent"]

def scan_upgrade_temp():
    return _scan(_upgrade_paths())

def scan_upgrade_temp_detail():
    paths = _upgrade_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_upgrade_temp():
    n = 0
    for p in _upgrade_paths():
        if os.path.exists(p):
            run_cmd(f'rd /s /q "{p}"')
            n += 1
    return f"已清理系统升级临时文件 {n} 个目录"


# ---------- 16. 崩溃转储 ----------
def _crash_paths():
    return [os.path.join(LOCALAPP, "CrashDumps"),
            r"C:\Windows\LiveKernelReports"]

def scan_crash_dumps():
    return _scan(_crash_paths())

def scan_crash_dumps_detail():
    paths = _crash_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_crash_dumps():
    n = _clean_dir_children(_crash_paths())
    return f"已清理崩溃转储 {n} 项"


# ---------- 17. 最近使用记录 ----------
def scan_recent():
    return _scan([os.path.join(APPDATA, r"Microsoft\Windows\Recent")])

def scan_recent_detail():
    p = os.path.join(APPDATA, r"Microsoft\Windows\Recent")
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_recent():
    n = safe_delete(os.path.join(APPDATA, r"Microsoft\Windows\Recent"))
    return f"已清理最近使用记录 {n} 项"


# ---------- 18. 跳转列表 ----------
def _jumplist_paths():
    base = os.path.join(APPDATA, r"Microsoft\Windows\Recent")
    return [os.path.join(base, "AutomaticDestinations"),
            os.path.join(base, "CustomDestinations")]

def scan_jump_lists():
    return _scan(_jumplist_paths())

def scan_jump_lists_detail():
    paths = _jumplist_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_jump_lists():
    n = _clean_dir_children(_jumplist_paths())
    return f"已清理跳转列表 {n} 项"


# ---------- 19. 打印队列残留 ----------
def scan_print_spool():
    return _scan([r"C:\Windows\System32\spool\PRINTERS"])

def scan_print_spool_detail():
    p = r"C:\Windows\System32\spool\PRINTERS"
    return _count_files([p]), _list_top_files([p], 5), [p]

def clean_print_spool():
    run_cmd("net stop spooler")
    n = _clean_dir_children([r"C:\Windows\System32\spool\PRINTERS"])
    run_cmd("net start spooler")
    return f"已清理打印队列残留 {n} 项（打印服务已重启）"


# ---------- 20. Internet 临时文件 ----------
def _inet_cache_paths():
    return [os.path.join(LOCALAPP, r"Microsoft\Windows\INetCache"),
            os.path.join(LOCALAPP, r"Microsoft\Windows\WebCache")]

def scan_inet_cache():
    return _scan(_inet_cache_paths())

def scan_inet_cache_detail():
    paths = _inet_cache_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_inet_cache():
    n = _clean_dir_children(_inet_cache_paths())
    return f"已清理 Internet 临时文件 {n} 项"


# ---------- 21. 资源管理器/运行框搜索历史 ----------
def scan_explorer_history():
    return 0  # 存储在注册表，无法预览大小

def scan_explorer_history_detail():
    # 注册表项：TypsPaths（地址栏历史）、RunMRU（运行框历史）、WordWheelQuery（搜索历史）
    reg_items = [
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\TypedPaths", "地址栏历史"),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\RunMRU",    "运行框历史"),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\WordWheelQuery", "搜索历史"),
    ]
    top = []
    for path, label in reg_items:
        ps = (
            f"$k = Get-Item -Path '{path}' -ErrorAction SilentlyContinue; "
            f"if ($k) {{ ($k.GetValueNames() | Where-Object {{ $_ -ne '(Default)' }}) | ForEach-Object {{ "
            f"  $v = (Get-ItemProperty -Path '{path}' -Name $_ -ErrorAction SilentlyContinue).$_; "
            f"  [PSCustomObject]@{{ Name = $v; Size = 0; MTime = '' }} "
            f"}} }} "
        )
        ok, out = run_ps(ps)
        if ok and out.strip():
            for line in out.strip().splitlines():
                # PSObject 表格格式：Name   Size   MTime
                vals = line.split()
                if vals:
                    top.append((f"{label}: {vals[0]}", 0, ""))
    top = top[:5]
    total = len(top)
    return total, top, [p for p, _ in reg_items]

def clean_explorer_history():
    try:
        import winreg
        # 清除搜索框历史
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Explorer\WordWheelQuery",
                                 0, winreg.KEY_ALL_ACCESS)
            while True:
                try:
                    sub = winreg.EnumValue(key, 0)
                    winreg.DeleteValue(key, sub[0])
                except OSError:
                    break
            winreg.CloseKey(key)
        except FileNotFoundError:
            pass
    except Exception:
        pass
    # 清除资源管理器地址栏历史
    run_ps("Remove-Item -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\TypedPaths' "
           "-Recurse -ErrorAction SilentlyContinue")
    # 清除运行对话框历史
    run_ps("Remove-Item -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\RunMRU' "
           "-Recurse -ErrorAction SilentlyContinue")
    return "已清除资源管理器/运行框搜索历史"


# ---------- 22. Adobe/Reader 缓存 ----------
def _adobe_paths():
    return [os.path.join(APPDATA, r"Adobe\Acrobat\DC\Cache"),
            os.path.join(LOCALAPP, r"Adobe\Acrobat\DC\Cache"),
            os.path.join(LOCALAPP, r"Adobe\Lightroom\Cache")]

def scan_adobe_cache():
    return _scan(_adobe_paths())

def scan_adobe_cache_detail():
    paths = _adobe_paths()
    return _count_files(paths), _list_top_files(paths, 5), paths

def clean_adobe_cache():
    n = _clean_dir_children(_adobe_paths())
    return f"已清理 Adobe 缓存 {n} 项"


# ==================== 清理项注册表 ====================
# id => (名称, 描述, 扫描函数, 详情扫描函数, 清理函数, 是否默认安全)
CLEAN_ITEMS = {
    "user_temp":      ("用户临时文件",     "当前用户 Temp 目录",                     scan_user_temp,      scan_user_temp_detail,      clean_user_temp,      True),
    "sys_temp":       ("系统临时文件",     "C:\\Windows\\Temp",                      scan_sys_temp,       scan_sys_temp_detail,       clean_sys_temp,       True),
    "wu_cache":       ("更新缓存",         "Windows Update 已下载的安装包",           scan_wu_cache,       scan_wu_cache_detail,       clean_wu_cache,       True),
    "recyclebin":     ("回收站",           "所有驱动器的回收站",                      scan_recyclebin,     scan_recyclebin_detail,     clean_recyclebin,     True),
    "thumbs":         ("缩略图缓存",       "资源管理器图标/缩略图缓存",               scan_thumbs,         scan_thumbs_detail,         clean_thumbs,         True),
    "dns":            ("DNS 缓存",         "DNS 解析缓存",                           scan_dns_cache,      scan_dns_cache_detail,      clean_dns_cache,      True),
    "win_old":        ("Windows.old",      "旧系统备份（占用巨大，确认不需要后清理）", scan_windows_old,    scan_windows_old_detail,    clean_windows_old,    False),
    "logs":           ("系统日志",         "CBS/DISM/WindowsUpdate 等安装日志",       scan_logs,           scan_logs_detail,           clean_logs,           True),
    "browser":        ("浏览器缓存",       "Chrome / Edge / Firefox 所有配置文件",    scan_browser,        scan_browser_detail,        clean_browser,        True),
    "prefetch":       ("预读取文件",       "Windows Prefetch 预读取缓存",             scan_prefetch,       scan_prefetch_detail,       clean_prefetch,       True),
    "memdump":        ("内存转储文件",     "蓝屏崩溃后的 Memory.dmp / Minidump",      scan_memdump,        scan_memdump_detail,        clean_memdump,        True),
    "wer":            ("错误报告",         "Windows Error Report 崩溃报告",           scan_wer,            scan_wer_detail,            clean_wer,            True),
    "delivery_opt":   ("传递优化缓存",     "Delivery Optimization 下载缓存",          scan_delivery_opt,   scan_delivery_opt_detail,   clean_delivery_opt,   True),
    "font_cache":     ("字体缓存",         "Windows 字体缓存服务缓存",                scan_font_cache,     scan_font_cache_detail,     clean_font_cache,     True),
    "upgrade_temp":   ("升级临时文件",     "$WINDOWS.~BT 等系统升级残留",             scan_upgrade_temp,   scan_upgrade_temp_detail,   clean_upgrade_temp,   True),
    "crash_dumps":    ("崩溃转储",         "应用崩溃转储 / LiveKernelReports",        scan_crash_dumps,    scan_crash_dumps_detail,    clean_crash_dumps,    True),
    "recent":         ("最近使用记录",     "最近打开的文件/文件夹记录",               scan_recent,         scan_recent_detail,         clean_recent,         True),
    "jump_lists":     ("跳转列表",         "任务栏右键跳转列表缓存",                  scan_jump_lists,     scan_jump_lists_detail,     clean_jump_lists,     True),
    "print_spool":    ("打印队列残留",     "打印后台残留文件",                        scan_print_spool,    scan_print_spool_detail,    clean_print_spool,    True),
    "inet_cache":     ("Internet 临时文件","INetCache / WebCache",                   scan_inet_cache,     scan_inet_cache_detail,     clean_inet_cache,     True),
    "explorer_hist":  ("搜索历史",         "资源管理器/运行框搜索历史",               scan_explorer_history, scan_explorer_history_detail, clean_explorer_history, True),
    "adobe_cache":    ("Adobe 缓存",       "Acrobat / Reader 缓存文件",               scan_adobe_cache,    scan_adobe_cache_detail,    clean_adobe_cache,    True),
}


def scan_all():
    """扫描全部清理项（不查详情，UI 首次进入时快）。

    Returns: {id: (名称, 描述, 大小, 文件数)}
    """
    result = {}
    for key, (name, desc, scanner, _scandet, _cleaner, _safe) in CLEAN_ITEMS.items():
        try:
            size = scanner()
        except Exception as e:
            log(f"扫描 {name} 失败: {e}", "WARN")
            size = 0
        result[key] = (name, desc, size, 0)
    return result


def scan_detail(key):
    """单个清理项的详情：(file_count, top_files, base_paths)
    top_files: [(path, size_bytes, mtime_str), ...] 最多 5 个
    """
    if key not in CLEAN_ITEMS:
        return 0, [], []
    name, _desc, _scanner, scandet, _cleaner, _safe = CLEAN_ITEMS[key]
    try:
        return scandet()
    except Exception as e:
        log(f"扫描详情 {name} 失败: {e}", "WARN")
        return 0, [], []


def clean_selected(keys, progress_cb=None, pre_sizes=None):
    """执行选中的清理项，返回 (释放总量字节, 报告行列表)

    progress_cb(done, total, name)：每完成一项回调（在清理线程内调用），
    供界面驱动清理进度条。
    pre_sizes: {key: 扫描阶段已知大小}。清理前大小直接复用，省去对
    大目录（浏览器缓存/临时文件等）多一趟全树遍历。
    """
    total = 0
    reports = []
    n = len(keys)
    for i, key in enumerate(keys):
        if key not in CLEAN_ITEMS:
            continue
        name, desc, scanner, _scandet, cleaner, _safe = CLEAN_ITEMS[key]
        try:
            before = (pre_sizes.get(key) if (pre_sizes and key in pre_sizes)
                      else scanner())
        except Exception:
            before = 0
        try:
            msg = cleaner()
        except Exception as e:
            msg = f"清理失败: {e}"
            log(f"{name} 清理异常: {e}", "ERROR")
        if key == "recyclebin":
            # 回收站走异步提交 API，删除在后台进行，无 after 可测，按提交量计释放
            freed = max(0, before)
        else:
            after = 0
            try:
                after = scanner()
            except Exception:
                pass
            freed = max(0, before - after)
        total += freed
        reports.append(f"[{name}] {msg} (释放 {fmt_size(freed)})")
        if progress_cb:
            try:
                progress_cb(i + 1, n, name)
            except Exception:
                pass
    return total, reports


def get_safe_keys():
    """返回默认安全清理项的 key 列表"""
    return [k for k, v in CLEAN_ITEMS.items() if v[5]]
