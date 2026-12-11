# -*- coding: utf-8 -*-
"""性能优化：启动项、服务、视觉效果、电源计划、内存释放、CPU核心、游戏模式、
   快速启动、休眠、透明效果、Game DVR、GPU调度、NTFS时间戳、SSD TRIM、
   待机内存清理、遥测禁用、处理器调度、系统响应速度"""
import ctypes
import json
import os
import shutil
import struct
import winreg
from core.utils import log, run_cmd, run_ps, reg_set, reg_get, app_root
from core import backup
from core import compat

HOMEDIR = os.environ.get("USERPROFILE", os.path.expanduser("~"))
STARTUP_BACKUP = os.path.join(app_root(), "backup", "startup_backup.json")

RUN_KEYS = [
    ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "所有用户"),
    ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "所有用户(32位)"),
    ("HKCU", winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "当前用户"),
]

STARTUP_DIRS = [
    os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"),
    os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp"),
]


# ==================== 启动项管理 ====================

def _exe_version_name(filepath):
    """从 exe/dll 文件的版本信息中提取 FileDescription 或 ProductName（与 Win 系统设置一致）"""
    try:
        if not filepath or not os.path.isfile(filepath):
            return None
        _ver = ctypes.WinDLL('version.dll', use_last_error=True)
        size = _ver.GetFileVersionInfoSizeW(filepath, None)
        if size <= 0:
            return None
        buf = ctypes.create_string_buffer(size)
        if not _ver.GetFileVersionInfoW(filepath, 0, size, buf):
            return None
        # 获取语言/代码页翻译表
        trans_ptr = ctypes.c_void_p()
        trans_len = ctypes.c_uint()
        if not _ver.VerQueryValueW(buf, r'\VarFileInfo\Translation',
                                    ctypes.byref(trans_ptr), ctypes.byref(trans_len)):
            return None
        trans_raw = ctypes.cast(trans_ptr, ctypes.POINTER(ctypes.c_uint16 * 2)).contents
        trans_str = f'{trans_raw[0]:04X}{trans_raw[1]:04X}'
        # 优先取 FileDescription，回退 ProductName
        for field in ('FileDescription', 'ProductName'):
            val_ptr = ctypes.c_void_p()
            val_len = ctypes.c_uint()
            sub = f'\\StringFileInfo\\{trans_str}\\{field}'
            if _ver.VerQueryValueW(buf, sub, ctypes.byref(val_ptr), ctypes.byref(val_len)) \
                    and val_len.value > 0:
                s = ctypes.wstring_at(val_ptr, val_len.value).rstrip('\x00')
                if s:
                    return s
    except Exception:
        pass
    return None


def _resolve_lnk(lnk_path):
    """解析 .lnk 快捷方式，返回目标 exe 路径；失败返回 None。
    用 WScript.Shell COM（pywin32 win32com，实测可用）；原先依赖的
    comtypes 未随项目分发，导致 .lnk 解析一直走降级路径。"""
    try:
        from win32com.client import Dispatch
        shortcut = Dispatch("WScript.Shell").CreateShortCut(lnk_path)
        target = shortcut.TargetPath
        return target if target and os.path.isfile(target) else None
    except Exception:
        return None


def _extract_exe_path(command):
    """从命令行字符串中提取 exe 路径（支持 .lnk 快捷方式）"""
    if not command:
        return None
    cmd = command.strip()
    import re
    # 匹配带引号路径 "...\xxx.exe" 或 "...\xxx.lnk"
    m = re.match(r'"([^"]+\.(?:exe|lnk|bat|cmd))"', cmd, re.IGNORECASE)
    if m:
        path = m.group(1)
        if path.lower().endswith('.lnk'):
            resolved = _resolve_lnk(path)
            return resolved if resolved else path
        return path
    # 匹配不带引号的可执行路径（可能含空格，到第一个 .exe/.bat/.cmd/.lnk 结束）
    # 先尝试不含空格的简单路径
    m = re.match(r'(\S+\.(?:exe|lnk|bat|cmd))\b', cmd, re.IGNORECASE)
    if m:
        path = m.group(1)
        if os.path.isfile(path):
            if path.lower().endswith('.lnk'):
                resolved = _resolve_lnk(path)
                return resolved if resolved else path
            return path
    # 含空格的不带引号路径：贪心匹配到 .exe 扩展名结束
    m = re.match(r'(.*?\.(?:exe|bat|cmd))\b', cmd, re.IGNORECASE)
    if m:
        path = m.group(1)
        if path.lower().endswith('.lnk'):
            resolved = _resolve_lnk(path)
            return resolved if resolved else path
        return path
    return None


# 缓存：同一个 exe 路径只查一次版本信息
_ver_cache: dict = {}
_icon_ppm_cache: dict = {}

_win32_k32 = None

def _get_win32_funcs():
    """延迟初始化 kernel32 并声明资源 API 原型，返回同一个 WinDLL 实例。
    关键：ctypes.WinDLL('kernel32') 每次创建都是新实例，argtypes/restype
    只对声明时所用的实例生效；在未声明的实例上调用 LoadLibraryExW 时，
    64 位句柄会被默认 c_int 截断，再传给 EnumResourceNamesW 等原生 API
    即产生 access violation（已实测导致随机闪退）。本模块的资源 API
    必须经由本函数返回的实例调用。"""
    global _win32_k32
    if _win32_k32 is not None:
        return _win32_k32
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint]
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    k32.FreeLibrary.argtypes = [ctypes.c_void_p]
    k32.EnumResourceNamesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_void_p]
    k32.FindResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    k32.FindResourceW.restype = ctypes.c_void_p
    k32.LoadResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k32.LoadResource.restype = ctypes.c_void_p
    k32.SizeofResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k32.LockResource.argtypes = [ctypes.c_void_p]
    k32.LockResource.restype = ctypes.c_void_p
    _win32_k32 = k32
    return k32


def extract_icon_ppm(exe_path, target_size=24):
    """从 exe 资源提取图标，返回 PPM 字节流供 tkinter PhotoImage(data=...) 使用。
    target_size=24 接近 Win 系统设置的小图标尺寸。"""
    if not exe_path or not os.path.isfile(exe_path):
        return None
    lower = exe_path.lower()
    if lower in _icon_ppm_cache:
        return _icon_ppm_cache[lower]

    try:
        k32 = _get_win32_funcs()   # 必须用已声明原型的同一实例（见函数注释）

        hmod = k32.LoadLibraryExW(exe_path, None, 0x00000002)
        if not hmod:
            return None

        groups = []
        def enum_callback(hModule, lpType, lpName, lParam):
            if lpName:
                groups.append(lpName)
            return True

        # 第 4 参 LONG_PTR 在 x64 上是 64 位，须用 c_ssize_t 而非 c_long
        ENUMRESNAMEPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p,
                                             ctypes.c_void_p, ctypes.c_void_p,
                                             ctypes.c_ssize_t)
        _proc = ENUMRESNAMEPROC(enum_callback)   # 局部持引用，防止回调期间被 GC
        k32.EnumResourceNamesW(hmod, ctypes.c_void_p(14), _proc, 0)
        if not groups:
            k32.FreeLibrary(hmod)
            _icon_ppm_cache[lower] = None
            return None

        for gname in groups:
            hres = k32.FindResourceW(hmod, gname, ctypes.c_void_p(14))
            if not hres:
                continue
            hglob = k32.LoadResource(hmod, hres)
            if not hglob:
                continue
            size = k32.SizeofResource(hmod, hres)
            data = k32.LockResource(hglob)
            if not data or size < 6:
                continue

            raw = bytes((ctypes.c_uint8 * size).from_address(data))
            count = struct.unpack_from('<H', raw, 4)[0]
            if count == 0:
                continue

            best_id = None
            best_diff = 999
            for i in range(count):
                off = 6 + i * 14
                ew = raw[off] if raw[off] < 256 else 256
                eh = raw[off + 1] if raw[off + 1] < 256 else 256
                diff = abs(ew - target_size) + abs(eh - target_size)
                if diff < best_diff:
                    best_diff = diff
                    best_id = struct.unpack_from('<H', raw, off + 12)[0]
            if best_id is None:
                continue

            hicon_res = k32.FindResourceW(hmod, ctypes.c_void_p(best_id), ctypes.c_void_p(3))
            if not hicon_res:
                continue
            hicon_glob = k32.LoadResource(hmod, hicon_res)
            if not hicon_glob:
                continue
            icon_size = k32.SizeofResource(hmod, hicon_res)
            icon_data = k32.LockResource(hicon_glob)
            if not icon_data or icon_size < 40:
                continue

            bi = struct.unpack_from('<IiiHHIIiiII',
                bytes((ctypes.c_uint8 * 40).from_address(icon_data)), 0)
            bi_w = max(bi[1], 1)
            xor_h = bi[2] // 2 if bi[2] > 0 else max(abs(bi[2]), 1)
            bpp = bi[5] if bi[5] else 32
            row_bytes = (bi_w * (bpp // 8) + 3) & ~3

            raw_px = (ctypes.c_uint8 * icon_size).from_address(icon_data)
            bg_r, bg_g, bg_b = 0x0e, 0x16, 0x31

            ppm_hdr = f'P6 {bi_w} {xor_h} 255 '.encode()
            rgb = bytearray(bi_w * xor_h * 3)

            if bpp >= 32:
                for y in range(xor_h):
                    for x in range(bi_w):
                        s = 40 + y * row_bytes + x * 4
                        b_v = raw_px[s] if s + 3 < icon_size else 0
                        g_v = raw_px[s+1] if s + 3 < icon_size else 0
                        r_v = raw_px[s+2] if s + 3 < icon_size else 0
                        a_v = raw_px[s+3] if s + 3 < icon_size else 0
                        d = (y * bi_w + x) * 3
                        if a_v < 10:
                            rgb[d], rgb[d+1], rgb[d+2] = bg_r, bg_g, bg_b
                        else:
                            a = a_v / 255.0
                            rgb[d] = int(r_v * a + bg_r * (1 - a))
                            rgb[d+1] = int(g_v * a + bg_g * (1 - a))
                            rgb[d+2] = int(b_v * a + bg_b * (1 - a))
            elif bpp == 24:
                for y in range(xor_h):
                    for x in range(bi_w):
                        s = 40 + y * row_bytes + x * 3
                        d = (y * bi_w + x) * 3
                        rgb[d] = raw_px[s+2] if s + 2 < icon_size else 0
                        rgb[d+1] = raw_px[s+1] if s + 2 < icon_size else 0
                        rgb[d+2] = raw_px[s] if s + 2 < icon_size else 0

            k32.FreeLibrary(hmod)
            result = ppm_hdr + bytes(rgb)
            _icon_ppm_cache[lower] = result
            return result

        k32.FreeLibrary(hmod)
        _icon_ppm_cache[lower] = None
        return None
    except Exception:
        _icon_ppm_cache[lower] = None
        return None


def _extract_display_name(name, command):
    """从名称和命令行提取友好的软件名称（优先 exe 版本信息的 FileDescription）"""
    # 1. 从 exe 版本信息提取友好名称（与 Windows 系统设置一致）
    exe_path = _extract_exe_path(command)
    if exe_path:
        exe_lower = exe_path.lower()
        if exe_lower not in _ver_cache:
            _ver_cache[exe_lower] = _exe_version_name(exe_path)
        ver_name = _ver_cache[exe_lower]
        if ver_name:
            return ver_name
    # 2. 回退：注册表值名去后缀
    if name:
        clean = name
        for ext in ('.exe', '.lnk', '.bat', '.cmd', '.vbs', '.url'):
            if clean.lower().endswith(ext):
                clean = clean[:-len(ext)]
                break
        if clean and not clean.startswith('{') and len(clean) < 60:
            return clean
    # 3. 回退：从命令行提取文件名
    if exe_path:
        basename = os.path.basename(exe_path)
        name_no_ext = os.path.splitext(basename)[0]
        if name_no_ext:
            return name_no_ext
    return name or "未知"


def list_startup():
    """枚举活动启动项，返回 [{name, display_name, command, source, enabled, icon_ppm}]"""
    items = []
    for tag, root, subkey, scope in RUN_KEYS:
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as k:
                i = 0
                while True:
                    try:
                        name, cmd, _ = winreg.EnumValue(k, i)
                        exe = _extract_exe_path(cmd)
                        items.append({
                            "name": name,
                            "display_name": _extract_display_name(name, cmd),
                            "command": cmd,
                            "source": f"{tag}\\...Run ({scope})",
                            "enabled": True,
                            "icon_ppm": extract_icon_ppm(exe) if exe else None,
                        })
                        i += 1
                    except OSError:
                        break
        except OSError:
            continue
    for d in STARTUP_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.lower() == 'desktop.ini':
                continue  # 系统配置文件，不是启动项
            full = os.path.join(d, f)
            lnk_target = None
            exe = full
            if f.lower().endswith('.lnk'):
                lnk_target = _resolve_lnk(full)
                exe = lnk_target or full
            items.append({
                "name": f,
                "display_name": _extract_display_name(f, exe),
                "command": exe,
                "source": "启动文件夹",
                "enabled": True,
                "icon_ppm": extract_icon_ppm(exe) if exe else None,
            })
    return items


def _add_to_backup(item):
    """将单个启动项加入备份"""
    os.makedirs(os.path.dirname(STARTUP_BACKUP), exist_ok=True)
    data = []
    if os.path.exists(STARTUP_BACKUP):
        try:
            with open(STARTUP_BACKUP, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = []
    for existing in data:
        if existing.get("name") == item.get("name") and existing.get("command") == item.get("command"):
            return
    data.append(item)
    with open(STARTUP_BACKUP, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _remove_from_backup(name, command):
    """从备份中移除单个启动项"""
    if not os.path.exists(STARTUP_BACKUP):
        return
    try:
        with open(STARTUP_BACKUP, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    data = [x for x in data if not (x.get("name") == name and x.get("command") == command)]
    with open(STARTUP_BACKUP, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def list_disabled_startup():
    """从备份中读取已禁用的启动项"""
    if not os.path.exists(STARTUP_BACKUP):
        return []
    try:
        with open(STARTUP_BACKUP, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []
    for item in data:
        item["enabled"] = False
        item["display_name"] = _extract_display_name(item.get("name", ""), item.get("command", ""))
    return data


def list_all_startup():
    """合并活动 + 已禁用的启动项列表（去重）"""
    active = list_startup()
    active_keys = {(it["name"], it["command"]) for it in active}
    disabled = list_disabled_startup()
    disabled = [it for it in disabled if (it.get("name"), it.get("command")) not in active_keys]
    return active + disabled


def disable_startup(name: str) -> tuple:
    """禁用指定启动项（单项备份后删除），返回 (成功?, 信息)"""
    item = None
    for it in list_startup():
        if it["name"] == name:
            item = it
            break
    if not item:
        return False, f"未找到启动项: {name}"
    _add_to_backup(item)
    for _tag, root, subkey, _scope in RUN_KEYS:
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
                return True, f"已禁用启动项: {name}"
        except OSError:
            continue
    for d in STARTUP_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f == name:
                dst = os.path.join(os.path.dirname(STARTUP_BACKUP), "startup_items")
                os.makedirs(dst, exist_ok=True)
                try:
                    shutil.move(os.path.join(d, f), os.path.join(dst, f))
                    return True, f"已禁用启动项: {name}"
                except OSError as e:
                    return False, str(e)
    return False, f"未找到启动项: {name}"


def enable_startup_item(name, command, source):
    """启用（恢复）单个启动项，返回 (成功?, 信息)"""
    if "Run" in source or "HKLM" in source or "HKCU" in source:
        hive = winreg.HKEY_LOCAL_MACHINE if source.startswith("HKLM") else winreg.HKEY_CURRENT_USER
        if "32位" in source:
            sub = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
        else:
            sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
        ok, _ = reg_set(hive, sub, name, command, winreg.REG_SZ)
        if ok:
            _remove_from_backup(name, command)
            return True, f"已启用启动项: {name}"
        return False, f"启用失败: {name}"
    elif "启动文件夹" in source:
        backup_dir = os.path.join(os.path.dirname(STARTUP_BACKUP), "startup_items")
        src_file = os.path.join(backup_dir, name)
        for d in STARTUP_DIRS:
            if d and os.path.isdir(d):
                dst_file = os.path.join(d, name)
                try:
                    shutil.move(src_file, dst_file)
                    _remove_from_backup(name, command)
                    return True, f"已启用启动项: {name}"
                except OSError:
                    continue
        return False, f"无法恢复启动文件夹项: {name}"
    return False, f"无法恢复: {name}"


def disable_all_startup():
    items = list_startup()
    success = 0
    for item in items:
        ok, _ = disable_startup(item["name"])
        if ok:
            success += 1
    return success, len(items), f"已禁用 {success}/{len(items)} 个启动项"


def enable_all_startup():
    items = list_disabled_startup()
    success = 0
    for item in items:
        ok, _ = enable_startup_item(item["name"], item.get("command", ""), item.get("source", ""))
        if ok:
            success += 1
    return success, len(items), f"已启用 {success}/{len(items)} 个启动项"


def restore_startup():
    success, total, msg = enable_all_startup()
    return success > 0, msg


# ==================== 服务管理 ====================

DISABLABLE_SERVICES = {
    "DiagTrack":          "诊断跟踪（遥测）",
    "dmwappushservice":   "WAP 推送消息路由",
    "MapsBroker":         "下载的地图管理器",
    "lfsvc":              "地理位置服务",
    "RemoteRegistry":     "远程注册表",
    "SharedAccess":       "Internet 连接共享",
    "WMPNetworkSvc":      "Windows Media Player 网络共享",
    "WSearch":            "Windows 搜索索引（禁用后搜索变慢）",
    "Fax":                "传真服务",
    "SCardSvr":           "智能卡服务",
    "TrkWks":             "分布式链接跟踪客户端",
    "SysMain":            "SysMain/Superfetch（SSD 用户可禁用）",
}


def list_services():
    ok, out = run_ps(
        "Get-CimInstance Win32_Service | Select-Object Name,DisplayName,State,StartMode | "
        "ConvertTo-Json -Compress", timeout=60)
    if not ok or not out:
        return []
    import json as _json
    try:
        data = _json.loads(out)
        if isinstance(data, dict):
            data = [data]
        return [{"name": s.get("Name", ""), "display": s.get("DisplayName", ""),
                 "status": s.get("State", ""), "start": s.get("StartMode", "")} for s in data]
    except Exception as e:
        log(f"解析服务列表失败: {e}", "ERROR")
        return []


def set_service(name: str, disable: bool) -> tuple:
    """禁用/启用服务"""
    mode = "disabled" if disable else "auto"
    ok, out = run_cmd(f'sc config "{name}" start= {mode}')
    if not ok:
        return False, f"设置失败: {out[:120]}"
    if disable:
        run_cmd(f'net stop "{name}"')
        return True, f"已停止并禁用服务: {name}"
    run_cmd(f'net start "{name}"')
    return True, f"已启用并启动服务: {name}"


# ==================== 视觉效果 ====================

def set_visual_effects(best_performance: bool = True) -> tuple:
    """切换视觉效果：最佳性能 / 恢复默认"""
    if best_performance:
        ok1, e1 = reg_set(winreg.HKEY_CURRENT_USER,
                          r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
                          "VisualFXSetting", 2)
        ok2, e2 = reg_set(winreg.HKEY_CURRENT_USER,
                          r"Control Panel\Desktop",
                          "UserPreferencesMask", struct.pack("BB", 0x90, 0x12), winreg.REG_BINARY)
        run_cmd("taskkill /f /im explorer.exe && start explorer.exe")
        return (ok1 and ok2), "已切换为最佳性能模式（资源管理器已重启）" if (ok1 and ok2) else f"失败: {e1} {e2}"
    else:
        ok, e = reg_set(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
                        "VisualFXSetting", 0)
        return ok, "已恢复默认视觉效果（注销后完全生效）" if ok else f"失败: {e}"


# ==================== 电源计划 ====================

HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE  = "e9a42b02-d5df-448d-aa66-38f4dd1d5a33"

def set_power_plan(plan: str = "high") -> tuple:
    if plan == "ultimate":
        guid = None
        ok, out = run_cmd(f"powercfg -duplicatescheme {ULTIMATE}", timeout=30)
        for tok in (out or "").split():
            tok = tok.strip("{}: ,")
            if len(tok) == 36 and tok.count("-") == 4:
                guid = tok
                break
        if not guid:
            ok, out = run_cmd("powercfg /list")
            for line in (out or "").splitlines():
                if "卓越性能" in line or "Ultimate" in line:
                    for tok in line.split():
                        tok = tok.strip("{}: ,")
                        if len(tok) == 36 and tok.count("-") == 4:
                            guid = tok
                            break
                if guid:
                    break
        if not guid:
            return False, "无法获取卓越性能计划 GUID，切换失败"
        ok, _ = run_cmd(f"powercfg /setactive {guid}")
    else:
        guid = HIGH_PERF if plan == "high" else "381b4222-f694-41f0-9685-ff5bb260df2e"
        ok, _ = run_cmd(f"powercfg /setactive {guid}")
    names = {"high": "高性能", "ultimate": "卓越性能", "balance": "平衡"}
    return ok, f"已切换电源计划: {names.get(plan, plan)}" if ok else "电源计划切换失败"


def get_current_power_plan() -> str:
    """获取当前电源计划名称"""
    ok, out = run_cmd("powercfg /getactivescheme")
    if ok and out:
        # 输出格式: 电源方案 GUID: xxx  (高性能)
        if "(" in out and ")" in out:
            start = out.index("(") + 1
            end = out.index(")", start)
            return out[start:end]
    return "未知"


# ==================== 内存释放 ====================

psapi = ctypes.WinDLL("psapi")
kernel32 = ctypes.WinDLL("kernel32")
# 同实例声明（64 位句柄不声明会被默认 c_int 截断）：
# GetCurrentProcess 返回 -1 伪句柄，截断后 OpenProcessToken 拿不到
# SeDebugPrivilege，内存释放对系统进程静默失效
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
kernel32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_void_p)]
kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
psapi.EmptyWorkingSet.argtypes = [ctypes.c_void_p]

def release_memory() -> str:
    """遍历进程调用 EmptyWorkingSet 释放物理内存"""
    class LUID(ctypes.Structure):
        _fields_ = [("LowPart", ctypes.c_uint32), ("HighPart", ctypes.c_int32)]
    class TOKEN_PRIVILEGES(ctypes.Structure):
        _fields_ = [("PrivilegeCount", ctypes.c_uint32),
                    ("Luid", LUID), ("Attributes", ctypes.c_uint32)]
    try:
        hToken = ctypes.c_void_p()
        kernel32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x28, ctypes.byref(hToken))
        luid = LUID()
        ctypes.windll.advapi32.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(luid))
        tp = TOKEN_PRIVILEGES(1, luid, 2)
        ctypes.windll.advapi32.AdjustTokenPrivileges(hToken, False, ctypes.byref(tp), 0, None, None)
    except Exception:
        pass

    arr = (ctypes.c_uint32 * 1024)()
    cb = ctypes.c_uint32()
    psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(cb))
    count = cb.value // 4
    cleaned = 0
    for i in range(count):
        pid = arr[i]
        if pid == 0:
            continue
        h = kernel32.OpenProcess(0x1F0FFF, False, pid)
        if h:
            if psapi.EmptyWorkingSet(h):
                cleaned += 1
            kernel32.CloseHandle(h)
    try:
        psapi.EmptyWorkingSet(kernel32.GetCurrentProcess())
    except Exception:
        pass
    return f"已对 {cleaned} 个进程执行内存整理"


def memory_status() -> dict:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
    return {"load": st.dwMemoryLoad, "total": st.ullTotalPhys,
            "avail": st.ullAvailPhys}


# ==================== CPU 核心停泊 ====================

def get_core_parking_status() -> str:
    """获取 CPU 核心停泊状态"""
    ok, out = run_cmd("powercfg /qh SCHEME_CURRENT SUB_PROCESSOR CPMINCORES", timeout=15)
    if not ok or not out:
        return "未知"
    # 解析当前交流/直流设置
    for line in out.splitlines():
        if "当前交流" in line or "Current AC" in line:
            if "0x00000064" in line or "100" in line:
                return "已禁用（100%核心不停泊）"
            elif "0x00000000" in line or "0%" in line:
                return "已启用（允许核心停泊）"
    return "未知"


def set_core_parking(disable: bool) -> tuple:
    """禁用/启用 CPU 核心停泊"""
    val = 100 if disable else 0
    ok, out = run_cmd(f"powercfg /setacvalueindex SCHEME_CURRENT SUB_PROCESSOR CPMINCORES {val}")
    run_cmd(f"powercfg /setdcvalueindex SCHEME_CURRENT SUB_PROCESSOR CPMINCORES {val}")
    run_cmd("powercfg /setactive SCHEME_CURRENT")
    if ok:
        return True, f"核心停泊已{'禁用（性能优先）' if disable else '启用（节能优先）'}"
    return False, "核心停泊设置失败"


# ==================== 系统响应速度 ====================

def get_system_responsiveness() -> str:
    """获取 Win32PrioritySeparation 当前值"""
    val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                  r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                  "Win32PrioritySeparation")
    if val == 0x26:
        return "已优化（前台优先）"
    elif val == 0x18:
        return "默认（平衡）"
    elif val == 0x28:
        return "后台优先（服务器模式）"
    return f"自定义 (0x{val:X})" if val is not None else "未知"


def set_system_responsiveness(optimize: bool) -> tuple:
    """优化系统响应速度：前台进程优先 / 恢复默认"""
    val = 0x26 if optimize else 0x18  # 0x26=前台优先(最佳响应), 0x18=默认
    ok, e = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                    "Win32PrioritySeparation", val, winreg.REG_DWORD)
    if ok:
        return True, f"系统响应速度已{'优化（前台优先）' if optimize else '恢复默认'}"
    return False, f"设置失败: {e}"


# ==================== 游戏模式 ====================

def get_game_mode() -> str:
    """获取游戏模式状态"""
    val = reg_get(winreg.HKEY_CURRENT_USER,
                  r"Software\Microsoft\GameBar",
                  "AutoGameModeEnabled")
    if val == 1:
        return "已开启"
    elif val == 0:
        return "已关闭"
    return "未设置（默认开启）"


def set_game_mode(enable: bool) -> tuple:
    """开启/关闭 Windows 游戏模式"""
    if not compat.is_feature_supported("game_mode"):
        return False, compat.get_unsupported_reason("game_mode")
    ok, e = reg_set(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\GameBar",
                    "AutoGameModeEnabled", 1 if enable else 0, winreg.REG_DWORD)
    if ok:
        return True, f"游戏模式已{'开启' if enable else '关闭'}"
    return False, f"设置失败: {e}"


# ==================== 快速启动 ====================

def get_fast_startup() -> str:
    """获取快速启动状态"""
    val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                  r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                  "HiberbootEnabled")
    if val == 1:
        return "已开启"
    elif val == 0:
        return "已关闭"
    return "未设置"


def set_fast_startup(enable: bool) -> tuple:
    """开启/关闭快速启动"""
    ok, e = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                    "HiberbootEnabled", 1 if enable else 0, winreg.REG_DWORD)
    if ok:
        return True, f"快速启动已{'开启' if enable else '关闭'}"
    return False, f"设置失败: {e}"


# ==================== 休眠 ====================

def get_hibernation() -> str:
    """获取休眠状态"""
    ok, out = run_cmd("powercfg /a", timeout=10)
    if not ok:
        return "未知"
    if "休眠" in out or "Hibernation" in out:
        for line in out.splitlines():
            if "休眠" in line and "不可用" not in line:
                return "已开启"
    return "已关闭"


def set_hibernation(enable: bool) -> tuple:
    """开启/关闭休眠（关闭可释放 hiberfil.sys 磁盘空间）"""
    cmd = "powercfg /hibernate on" if enable else "powercfg /hibernate off"
    ok, _ = run_cmd(cmd, timeout=15)
    if ok:
        return True, f"休眠已{'开启' if enable else '关闭（释放 hiberfil.sys 空间）'}"
    return False, "休眠设置失败"


# ==================== 透明效果 ====================

def get_transparency() -> str:
    val = reg_get(winreg.HKEY_CURRENT_USER,
                  r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                  "EnableTransparency")
    if val == 1:
        return "已开启"
    elif val == 0:
        return "已关闭"
    return "未设置"


def set_transparency(enable: bool) -> tuple:
    """开启/关闭透明效果"""
    ok, e = reg_set(winreg.HKEY_CURRENT_USER,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                    "EnableTransparency", 1 if enable else 0, winreg.REG_DWORD)
    if ok:
        run_cmd("taskkill /f /im explorer.exe && start explorer.exe")
        return True, f"透明效果已{'开启' if enable else '关闭'}（资源管理器已重启）"
    return False, f"设置失败: {e}"


# ==================== Game DVR / Game Bar ====================

def get_game_dvr() -> str:
    val = reg_get(winreg.HKEY_CURRENT_USER,
                  r"SystemSettings\GameDVR",
                  "Enabled")
    if val == 0:
        return "已关闭"
    elif val is None:
        # 检查另一处
        val2 = reg_get(winreg.HKEY_CURRENT_USER,
                       r"Software\Microsoft\Windows\CurrentVersion\GameDVR",
                       "AppCaptureEnabled")
        if val2 == 0:
            return "已关闭"
    return "已开启"


def set_game_dvr(disable: bool) -> tuple:
    """关闭/开启 Game DVR（后台录制影响性能）"""
    ok1, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"SystemSettings\GameDVR",
                     "Enabled", 0 if disable else 1, winreg.REG_DWORD)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\GameDVR",
                     "AppCaptureEnabled", 0 if disable else 1, winreg.REG_DWORD)
    # 同时设置游戏栏允许录制
    ok3, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\GameBar",
                     "ShowStartupPanel", 0 if disable else 1, winreg.REG_DWORD)
    if ok1 or ok2:
        return True, f"Game DVR 已{'关闭（减少后台性能占用）' if disable else '开启'}"
    return False, "Game DVR 设置失败"


# ==================== 硬件加速 GPU 调度 ====================

def get_gpu_scheduling() -> str:
    val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                  r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                  "HwSchMode")
    if val == 2:
        return "已开启"
    elif val == 1:
        return "已关闭"
    return "不支持/未设置"


def set_gpu_scheduling(enable: bool) -> tuple:
    """开启/关闭硬件加速 GPU 调度（需重启生效）"""
    if not compat.is_feature_supported("gpu_scheduling"):
        return False, compat.get_unsupported_reason("gpu_scheduling")
    ok, e = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                    "HwSchMode", 2 if enable else 1, winreg.REG_DWORD)
    if ok:
        return True, f"硬件加速GPU调度已{'开启（需重启生效）' if enable else '关闭（需重启生效）'}"
    return False, f"设置失败: {e}"


# ==================== NTFS 最后访问时间戳 ====================

def get_ntfs_last_access() -> str:
    ok, out = run_cmd("fsutil behavior query disablelastaccess", timeout=10)
    if ok and out:
        if "1" in out or "Enabled" in out:
            return "已禁用（已优化）"
        elif "0" in out or "Disabled" in out:
            return "已启用"
    return "未知"


def set_ntfs_last_access(disable: bool) -> tuple:
    """禁用/启用 NTFS 最后访问时间戳（禁用可提升磁盘性能）"""
    cmd = "fsutil behavior set disablelastaccess 1" if disable else "fsutil behavior set disablelastaccess 0"
    ok, _ = run_cmd(cmd, timeout=10)
    if ok:
        return True, f"NTFS 最后访问时间戳已{'禁用（提升磁盘性能）' if disable else '启用'}"
    return False, "设置失败"


# ==================== NTFS 8.3 短文件名 ====================

def get_ntfs_83name() -> str:
    ok, out = run_cmd("fsutil behavior query disable8dot3", timeout=10)
    if ok and out:
        if "1" in out:
            return "已禁用（已优化）"
        elif "0" in out:
            return "已启用"
    return "未知"


def set_ntfs_83name(disable: bool) -> tuple:
    """禁用/启用 NTFS 8.3 短文件名（禁用可提升文件系统性能）"""
    cmd = "fsutil behavior set disable8dot3 1" if disable else "fsutil behavior set disable8dot3 0"
    ok, _ = run_cmd(cmd, timeout=10)
    if ok:
        return True, f"NTFS 8.3 短文件名已{'禁用（提升文件系统性能）' if disable else '启用'}"
    return False, "设置失败"


# ==================== SSD TRIM 优化 ====================

def run_ssd_trim() -> tuple:
    """对 C 盘执行 TRIM 优化（SSD 专用）"""
    ok, out = run_cmd("defrag C: /o", timeout=120)
    if ok:
        return True, "SSD TRIM 优化已完成"
    return False, f"TRIM 优化失败: {(out or '')[:100]}"


# ==================== 待机内存清理 ====================

def clear_standby_list() -> tuple:
    """清理待机内存（Standby List）"""
    # 使用 RAMMap 类似原理：通过 NTSetSystemInformation 的 SystemFileCacheInformation
    # 但更可靠的是使用 EmptyWorkingSet + 内存压力
    try:
        # 先释放所有进程工作集
        result = release_memory()
        # 额外调用 SetSystemFileCacheSize 重置系统文件缓存
        ntdll = ctypes.WinDLL("ntdll")
        # SystemFileCacheInformation = 15
        class SYSTEM_FILECACHE_INFORMATION(ctypes.Structure):
            _fields_ = [("CurrentSize", ctypes.c_uint64),
                        ("PeakSize", ctypes.c_uint64),
                        ("PageFaultCount", ctypes.c_uint32),
                        ("MinimumWorkingSet", ctypes.c_uint32),
                        ("MaximumWorkingSet", ctypes.c_uint32),
                        ("CurrentSizeIncludingTransitionInPages", ctypes.c_uint64),
                        ("PeakSizeIncludingTransitionInPages", ctypes.c_uint64),
                        ("TransitionRePurposeCount", ctypes.c_uint32),
                        ("Flags", ctypes.c_uint32)]
        info = SYSTEM_FILECACHE_INFORMATION()
        info.CurrentSize = 0
        info.PeakSize = 0
        info.PageFaultCount = 0
        info.MinimumWorkingSet = 0  # 清空
        info.MaximumWorkingSet = 0  # 清空
        ntdll.NtSetSystemInformation(15, ctypes.byref(info), ctypes.sizeof(info))
        return True, f"待机内存清理完成。{result}"
    except Exception as e:
        # 降级：仅释放工作集
        result = release_memory()
        return True, f"内存清理完成（降级模式）。{result}"


# ==================== 遥测禁用 ====================

def get_telemetry_status() -> str:
    val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                  r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                  "AllowTelemetry")
    if val == 0:
        return "已禁用（已优化）"
    elif val == 1:
        return "仅安全数据"
    elif val == 3:
        return "完全遥测（默认）"
    return "未设置"


def set_telemetry(disable: bool) -> tuple:
    """禁用/恢复 Windows 遥测"""
    if disable:
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                         r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                         "AllowTelemetry", 0, winreg.REG_DWORD)
        # 禁用诊断跟踪服务
        run_cmd('sc config DiagTrack start= disabled')
        run_cmd('net stop DiagTrack')
        # 禁用 dmwappushservice
        run_cmd('sc config dmwappushservice start= disabled')
        run_cmd('net stop dmwappushservice')
        # 禁用兼容性遥测
        run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser" /DISABLE')
        run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\ProgramDataUpdater" /DISABLE')
        return True, "遥测已禁用（DiagTrack/dmwappushservice 已停止，计划任务已禁用）"
    else:
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                         r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                         "AllowTelemetry", 3, winreg.REG_DWORD)
        run_cmd('sc config DiagTrack start= auto')
        run_cmd('net start DiagTrack')
        run_cmd('sc config dmwappushservice start= auto')
        run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser" /ENABLE')
        run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\ProgramDataUpdater" /ENABLE')
        return True, "遥测已恢复默认（完全）"


# ==================== 处理器调度 ====================

def get_processor_scheduling() -> str:
    val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                  r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                  "Win32PrioritySeparation")
    # 0x26 = 前台优先, 0x18 = 平衡, 0x28 = 后台优先
    if val == 0x26:
        return "前台优先（程序）"
    elif val == 0x28:
        return "后台优先（服务）"
    return "平衡（默认）"


def set_processor_scheduling(mode: str) -> tuple:
    """设置处理器调度优先级: programs=前台优先, background=后台优先, balance=平衡"""
    val = {"programs": 0x26, "background": 0x28, "balance": 0x18}.get(mode, 0x18)
    names = {"programs": "前台优先（程序）", "background": "后台优先（服务）", "balance": "平衡（默认）"}
    ok, e = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                    "Win32PrioritySeparation", val, winreg.REG_DWORD)
    if ok:
        return True, f"处理器调度已切换为: {names.get(mode, mode)}"
    return False, f"设置失败: {e}"


# ==================== Windows 搜索索引 ====================

def get_search_index() -> str:
    """获取 Windows 搜索索引服务状态"""
    ok, out = run_cmd('sc query WSearch', timeout=10)
    if not ok:
        return "未知"
    if "RUNNING" in out:
        return "运行中"
    elif "STOPPED" in out:
        return "已停止"
    return "未知"


def set_search_index(disable: bool) -> tuple:
    """禁用/启用 Windows 搜索索引"""
    if disable:
        run_cmd('sc config WSearch start= disabled')
        run_cmd('net stop WSearch')
        return True, "Windows 搜索索引已禁用（SSD用户可安全禁用）"
    else:
        run_cmd('sc config WSearch start= delayed-auto')
        run_cmd('net start WSearch')
        return True, "Windows 搜索索引已启用"


# ==================== 系统通知/广告 ====================

def set_tips_notifications(disable: bool) -> tuple:
    """关闭/开启 Windows 推荐提示和锁屏广告"""
    if disable:
        # 关闭锁屏上的提示/广告
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338388Enabled", 0, winreg.REG_DWORD)
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338389Enabled", 0, winreg.REG_DWORD)
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-310093Enabled", 0, winreg.REG_DWORD)
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338393Enabled", 0, winreg.REG_DWORD)
        # 关闭 "获取提示/技巧"
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338388Enabled", 0, winreg.REG_DWORD)
        # 关闭设置中的推广
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SystemPaneSuggestionsEnabled", 0, winreg.REG_DWORD)
        return True, "已关闭 Windows 推送通知和广告"
    else:
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338388Enabled", 1, winreg.REG_DWORD)
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SubscribedContent-338389Enabled", 1, winreg.REG_DWORD)
        reg_set(winreg.HKEY_CURRENT_USER,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                "SystemPaneSuggestionsEnabled", 1, winreg.REG_DWORD)
        return True, "已恢复 Windows 推送通知和广告"


# ==================== 系统延迟优化 ====================

def set_network_throttling(disable: bool) -> tuple:
    """禁用/启用网络节流（禁用可降低游戏网络延迟）"""
    if disable:
        ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
                        "NetworkThrottlingIndex", 0xFFFFFFFF, winreg.REG_DWORD)
        # 提升系统响应优先级
        reg_set(winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
                "SystemResponsiveness", 0, winreg.REG_DWORD)
        # 游戏场景优先级提升
        reg_set(winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
                "GPU Priority", 8, winreg.REG_DWORD)
        reg_set(winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
                "Priority", 6, winreg.REG_DWORD)
        if ok:
            return True, "网络节流已禁用 + 游戏场景优先级已提升"
        return False, "设置失败"
    else:
        ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
                        "NetworkThrottlingIndex", 10, winreg.REG_DWORD)
        reg_set(winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
                "SystemResponsiveness", 20, winreg.REG_DWORD)
        if ok:
            return True, "网络节流已恢复默认"
        return False, "设置失败"


# ==================== 一键性能优化 ====================

def one_click_optimize() -> list:
    """执行一键性能优化，返回操作结果列表（含兼容性检查）"""
    results = []
    
    # 1. 视觉效果 → 最佳性能
    ok, msg = set_visual_effects(True)
    results.append(("视觉效果", ok, msg))
    
    # 2. 电源计划 → 高性能
    ok, msg = set_power_plan("high")
    results.append(("电源计划", ok, msg))
    
    # 3. CPU 核心停泊 → 禁用
    if compat.is_feature_supported("core_parking"):
        ok, msg = set_core_parking(True)
        results.append(("CPU核心停泊", ok, msg))
    else:
        results.append(("CPU核心停泊", False, compat.get_unsupported_reason("core_parking")))
    
    # 4. 系统响应速度 → 前台优先
    ok, msg = set_system_responsiveness(True)
    results.append(("系统响应", ok, msg))
    
    # 5. NTFS 时间戳 → 禁用
    if compat.is_feature_supported("ntfs_last_access"):
        ok, msg = set_ntfs_last_access(True)
        results.append(("NTFS时间戳", ok, msg))
    else:
        results.append(("NTFS时间戳", False, compat.get_unsupported_reason("ntfs_last_access")))
    
    # 6. NTFS 8.3 → 禁用
    ok, msg = set_ntfs_83name(True)
    results.append(("NTFS 8.3短名", ok, msg))
    
    # 7. 遥测 → 禁用
    if compat.is_feature_supported("telemetry_enhanced"):
        ok, msg = set_telemetry(True)
        results.append(("遥测禁用", ok, msg))
    else:
        results.append(("遥测禁用", False, "当前系统版本不支持增强遥测控制"))
    
    # 8. 网络节流 → 禁用
    if compat.is_feature_supported("network_throttling"):
        ok, msg = set_network_throttling(True)
        results.append(("网络节流", ok, msg))
    else:
        results.append(("网络节流", False, compat.get_unsupported_reason("network_throttling")))
    
    # 9. 推送通知 → 关闭
    ok, msg = set_tips_notifications(True)
    results.append(("推送广告", ok, msg))
    
    # 10. 内存释放
    msg = release_memory()
    results.append(("内存释放", True, msg))
    
    return results


# ==================== 手动快照备份 ====================

def snapshot_backup() -> tuple:
    """手动快照备份：采集性能优化分类当前状态（不改动系统）"""
    from core import backup
    backup.backup_registry("performance", "visual_effects", "视觉效果",
                           winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
                           "VisualFXSetting")
    backup.backup_registry("performance", "sys_responsiveness", "系统响应速度",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                           "Win32PrioritySeparation")
    backup.backup_registry("performance", "game_mode", "游戏模式",
                           winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\GameBar",
                           "AutoGameModeEnabled")
    backup.backup_registry("performance", "fast_startup", "快速启动",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                           "HiberbootEnabled")
    backup.backup_registry("performance", "gpu_scheduling", "硬件加速GPU调度",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                           "HwSchMode")
    backup.backup_registry("performance", "telemetry", "Windows遥测",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                           "AllowTelemetry")
    backup.backup_registry("performance", "proc_scheduling", "处理器调度",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                           "Win32PrioritySeparation")
    backup.backup_service("performance", "telemetry_diagtrack", "遥测服务DiagTrack", "DiagTrack")
    backup.backup_service("performance", "telemetry_dmwappush", "WAP推送服务", "dmwappushservice")
    backup.backup_service("performance", "search_index", "Windows搜索索引", "WSearch")
    return True, "性能优化状态已手动备份（10 项）"
