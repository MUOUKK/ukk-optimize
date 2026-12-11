# -*- coding: utf-8 -*-
"""右键菜单管理：列出并禁用/启用 Windows 资源管理器右键菜单项（Shell 扩展）。

采用微软支持的 `LegacyDisable` 值（Windows 10+）做开关：值为 1 时
系统忽略该扩展、菜单项消失；删除该值即恢复。改动可逆、不删除原键。

菜单项原始名多为子键名 / CLSID，这里额外做「友好名」解析：
  - GUID 子键名 → 查 HKCR\\CLSID\\{guid} 默认值（支持 @module,-id 间接字符串）
  - 常见内置项（Sharing/SendTo/WorkFolders…）→ 中文名
  - 「Open With Xxx」→ 「打开方式 · 软件名」
"""
import ctypes
import os
import re
import subprocess
import time
import winreg
from core.utils import reg_get, reg_set

LOCATIONS = [
    ("文件", r"*\shellex\ContextMenuHandlers"),
    ("目录", r"Directory\shellex\ContextMenuHandlers"),
    ("目录背景", r"Directory\Background\shellex\ContextMenuHandlers"),
    ("所有对象", r"AllFilesystemObjects\shellex\ContextMenuHandlers"),
    # 静态菜单项（shell verb）：Git/VS/终端类软件「在此打开」入口注册在这里
    ("文件夹菜单", r"Directory\shell"),
    ("桌面菜单", r"Directory\Background\shell"),
]

# 纯系统静态 verb：Explorer 内置或默认隐藏，无管理意义
_SYSTEM_STATIC = {
    "cmd", "powershell", "find", "explore", "open", "opennewprocess",
    "opennewtab", "opennewwindow", "pintohome", "removeproperties",
    "updateencryptionsettings", "wsl", "runas", "encrypted",
}

_LOC_SUB = dict(LOCATIONS)
_ROOT = winreg.HKEY_CLASSES_ROOT

_GUID_RE = re.compile(r"^\{[0-9A-Fa-f-]{36}\}$")

# 常见内置 / 第三方扩展子键名 → 显示名（中文优先）
KNOWN = {
    "Sharing": "共享",
    "WorkFolders": "工作文件夹",
    "SendTo": "发送到",
    "CopyAsPathMenu": "复制为路径",
    "ModernSharing": "共享",
    "NvCplDesktopContext": "NVIDIA 控制面板",
    "Open With": "打开方式",
    "New": "新建",
    "Offline Files": "脱机文件",
    "cloudmusic": "网易云音乐",
    "WinRAR": "WinRAR",
    "7-Zip": "7-Zip",
    "QingNseContextMenu": "WPS 右键菜单",
    "qkdesktopshellext": "WPS 桌面扩展",
    # 静态菜单项常见注册名
    "AnyCode": "使用 Visual Studio 打开",
    "git_gui": "Git 图形界面（GUI）",
    "git_shell": "Git 终端（Bash）",
    "OpenProjectInCodex": "在 ChatGPT 中打开项目",
}

# InprocServer32 DLL 基名 → 显示名（默认值为空的 GUID 项的回退）
_DLL_KNOWN = {
    "cscui.dll": "脱机文件",
}

# 关键字子串匹配（更具体者在前），用于识别常见软件扩展
_KEYWORDS = [
    ("kwpsshell", "WPS Office"),
    ("qingshell", "WPS 轻办公"),
    ("qingnse", "WPS 右键菜单"),
    ("hrshred", "火绒文件粉碎"),
    ("hrshell", "火绒右键菜单"),
    ("winrar", "WinRAR"),
    ("7-zip", "7-Zip"),
    ("7zip", "7-Zip"),
    ("nvidia", "NVIDIA"),
    ("wps", "WPS Office"),
]


def _resolve_indirect(s):
    """解析 @module,-id 形式的间接字符串为本地化显示名（RegLoadMUIStringW）"""
    s = (s or "").strip()
    if not s:
        return ""
    if not s.startswith("@"):
        return s
    try:
        advapi = ctypes.windll.advapi32
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.c_uint32(1024)
        r = advapi.RegLoadMUIStringW(None, s, buf, 1024, ctypes.byref(n), 0, None)
        if r == 0 and buf.value:
            return buf.value
    except Exception:
        pass
    # 解析失败：退回模块文件基名（如 shell32.dll → shell32）
    s2 = s.lstrip("@")
    s2 = re.sub(r",-?\d+$", "", s2)
    base = os.path.basename(s2)
    return base.rsplit(".", 1)[0] if "." in base else base


def _clean(s):
    """去掉 COM 注册名常见的末尾「 Class」后缀"""
    s = (s or "").strip()
    if s.lower().endswith(" class"):
        s = s[:-len(" class")].rstrip()
    return s


def _clsid_display(guid):
    """读 HKCR\\CLSID\\{guid} 默认值并解析为可读名；失败返回 None"""
    sub = "CLSID\\" + guid
    val = reg_get(_ROOT, sub, "")
    if val:
        disp = _resolve_indirect(str(val).strip())
        if disp:
            return _clean(disp)
    # 默认值为空 → 回退到 InprocServer32 的 DLL 基名（比裸 GUID 可读）
    dll = reg_get(_ROOT, sub + "\\InprocServer32", "")
    if dll:
        base = os.path.basename(str(dll).strip()).lower()
        return _DLL_KNOWN.get(base, base.rsplit(".", 1)[0])
    return None


def _match_keyword(s):
    low = (s or "").lower()
    for key, label in _KEYWORDS:
        if key in low:
            return label
    return None


def friendly_name(name, clsid=""):
    """把原始子键名解析为友好显示名。"""
    n = (name or "").strip()
    if not n:
        return name
    # GUID 子键名 → 查 CLSID 显示名
    if _GUID_RE.match(n):
        return _clsid_display(n) or n
    # 直接命中内置映射
    if n in KNOWN:
        return KNOWN[n]
    # 「Open With Xxx」 → 「打开方式 · 软件名」
    if n.lower().startswith("open with"):
        rest = n[len("Open With"):].strip()
        return "打开方式 · " + (_match_keyword(rest) or rest)
    # 子键名关键字匹配：确定的软件名（火绒/WinRAR…）优先于 CLSID 反查 ——
    # COM 注册名多为无意义内部名（如 HRShellExt），不如关键字名可读
    kw = _match_keyword(n)
    if kw:
        return kw
    # 按 CLSID 反查程序真实显示名
    cls = (clsid or "").strip()
    if cls and _GUID_RE.match(cls):
        disp = _clsid_display(cls)
        if disp:
            return disp
    return n


def _static_display(sub, name):
    """静态 shell 菜单项显示名：KNOWN → MUIVerb/默认值（支持间接字符串）→ 键名"""
    if name in KNOWN:
        return KNOWN[name]
    for val_name in ("MUIVerb", ""):
        v = reg_get(_ROOT, sub, val_name)
        if not v:
            continue
        s = str(v).strip()
        if not s:
            continue
        if s.startswith("@"):
            s = _resolve_indirect(s)
            # 解析失败会退回模块基名（如 msvcp140），不如键名可读
            if not s or s == os.path.basename(
                    re.sub(r",-?\d+$", "", str(v).lstrip("@"))).rsplit(".", 1)[0]:
                continue
        # 去掉 & 快捷键标记（如 "Open Git &GUI here"）
        s = re.sub(r"\s+", " ", s.replace("&", "")).strip()
        if s:
            return s
    return name


def list_handlers():
    """列出所有右键菜单处理器，返回 [{name, clsid, loc, disabled, display}]"""
    items = []
    for loc_name, sub in LOCATIONS:
        is_static = sub.endswith("\\shell")
        try:
            with winreg.OpenKey(_ROOT, sub, 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(k, i)
                    except OSError:
                        break
                    i += 1
                    if is_static and name.lower() in _SYSTEM_STATIC:
                        continue
                    full = sub + "\\" + name
                    # 静态项无 CLSID，显示名取 MUIVerb/默认值
                    if is_static:
                        clsid = ""
                        display = _static_display(full, name)
                    else:
                        clsid = reg_get(_ROOT, full, "") or ""
                        display = friendly_name(name, clsid)
                    disabled = reg_get(_ROOT, full, "LegacyDisable") is not None
                    items.append({"name": name, "clsid": clsid,
                                  "loc": loc_name, "disabled": disabled,
                                  "display": display})
        except OSError:
            continue
    return items


def set_disabled(loc_name, name, disable):
    """启用/禁用某个右键菜单处理器。返回 (成功?, 信息)"""
    sub = _LOC_SUB.get(loc_name)
    if not sub:
        return False, "未知位置"
    full = sub + "\\" + name
    if disable:
        # LegacyDisable 以 REG_SZ 空串为微软标准形态（存在即禁用，两种键通用）
        ok, msg = reg_set(_ROOT, full, "LegacyDisable", "",
                          vtype=winreg.REG_SZ)
        return ok, ("已禁用，重启资源管理器后生效" if ok
                    else f"禁用失败：{msg}")
    try:
        with winreg.OpenKey(_ROOT, full, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.DeleteValue(k, "LegacyDisable")
        return True, "已启用，重启资源管理器后生效"
    except FileNotFoundError:
        return True, "已启用该菜单项（原本未禁用）"
    except OSError as e:
        return False, str(e)


def _no_window():
    return subprocess.CREATE_NO_WINDOW if hasattr(subprocess,
                                                  "CREATE_NO_WINDOW") else 0


def restart_explorer():
    """重启资源管理器，使右键菜单更改立即生效。返回 (成功?, 信息)

    桌面与任务栏会闪黑数秒后自动恢复；任何异常路径都兜底拉起 explorer，
    不会让桌面停在无响应状态。
    """
    def _launch():
        try:
            subprocess.Popen(["explorer.exe"],
                             creationflags=_no_window())
        except Exception:
            pass

    try:
        # 优雅关闭（explorer 保存状态后退出）
        subprocess.run(["taskkill", "/IM", "explorer.exe"],
                       capture_output=True, timeout=10,
                       creationflags=_no_window())
        time.sleep(0.8)
        # 仍存活则强杀
        subprocess.run(["taskkill", "/F", "/IM", "explorer.exe"],
                       capture_output=True, timeout=10,
                       creationflags=_no_window())
        time.sleep(0.5)
        _launch()
        time.sleep(1.0)
        # 确认已重新拉起
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq explorer.exe"],
                           capture_output=True, timeout=10,
                           creationflags=_no_window())
        out = r.stdout.decode("gbk", errors="replace") if r.stdout else ""
        if "explorer.exe" not in out:
            _launch()
        return True, "资源管理器已重启，菜单更改已生效"
    except Exception as e:
        _launch()
        return False, f"重启异常（{e}），已尝试重新拉起资源管理器"