# -*- coding: utf-8 -*-
"""字体可用性检测与回退策略。

为什么要这个模块？
- 默认硬编码的 "Microsoft YaHei UI" 在 Win10 1507-1607 早期版本上不存在
- "Consolas" 在所有 Win Vista+ 都存在，是稳定的英文等宽字体
- 不同用户的 Windows 语言包/主题/可选字体功能可能精简 YaHei 系列
- 通过扫描系统所有可用字体，挑出最合适的中文/等宽字体，避免出现
  "字体不存在" 时 tkinter 静默 fallback 到丑陋系统默认字体

使用：
    from ui.font_compat import pick_font, check_fonts
    f = pick_font("Microsoft YaHei UI")  # 返回系统中第一个可用的回退字体
    result = check_fonts()               # 返回 CheckResult 列表
"""
import os
import sys
import shutil
import ctypes
import winreg
import tkinter as tk
from tkinter import font as tkfont

# 候选字体优先级（从前到后依次尝试）
# 1) Windows 默认 UI 字体（Win10 1703+）
# 2) Windows 经典中文 UI（Win10 早期）
# 3) 微软雅黑（Win Vista+ 全部都有）
# 4) 其他中文 UI 字体
# 5) 系统默认（兜底，绝不会缺）
_CN_FONT_CANDIDATES = [
    "Microsoft YaHei UI",       # Win10 1703+ (Build 15063+)
    "Microsoft YaHei",          # Vista+ 全有
    "微软雅黑",                  # 中文本地名
    "PingFang SC",              # macOS 移植字体（部分用户装了）
    "Source Han Sans CN",       # 思源黑体
    "Noto Sans CJK SC",         # Linux 移植字体
    "SimSun",                   # 宋体（XP 时代）
    "NSimSun",                  # 新宋体
    "Segoe UI",                 # Win 英文 UI（不含中文，但不会崩）
    "Arial",
]

_MONO_FONT_CANDIDATES = [
    "Consolas",                 # Vista+ 全部都有
    "Cascadia Mono",            # Win10 1903+ (Build 18362+)
    "Cascadia Code",
    "JetBrains Mono",
    "Source Code Pro",
    "Menlo",                    # macOS
    "Courier New",              # 全 Windows 都有
    "Lucida Console",           # 全 Windows 都有
]

_FAMILY_CACHE = None  # 系统所有字体家族名缓存


def _list_font_families():
    """返回当前系统所有可用字体家族（tkinter 枚举）。缓存。"""
    global _FAMILY_CACHE
    if _FAMILY_CACHE is not None:
        return _FAMILY_CACHE
    try:
        # 必须有一个 root 窗口才能调用 font.families()
        # 用一个临时 hidden 根
        if not tk._default_root:
            r = tk.Tk()
            r.withdraw()
            try:
                families = set(tkfont.families())
            finally:
                r.destroy()
        else:
            families = set(tkfont.families())
        _FAMILY_CACHE = families
        return families
    except Exception:
        # tkinter 不可用时返回空集
        return set()


def _refresh_font_cache():
    """清除字体缓存（用于安装新字体后重新扫描）"""
    global _FAMILY_CACHE
    _FAMILY_CACHE = None


def is_font_available(name):
    """判断指定字体是否在系统中存在"""
    if not name:
        return False
    return name in _list_font_families()


def pick_font(preferred, fallback_pool=None, default="Segoe UI"):
    """从 preferred 开始，依次在 fallback_pool 里挑第一个系统中可用的字体。

    Args:
        preferred: 期望字体名（如 "Microsoft YaHei UI"）
        fallback_pool: 候选字体列表，None 时按 UI/等宽自动选
        default: 实在找不到时的兜底（默认 Segoe UI，所有 Win 都有）

    Returns:
        系统中实际可用的字体名（字符串）
    """
    candidates = [preferred]
    if fallback_pool:
        candidates.extend(fallback_pool)
    elif fallback_pool is None:
        # 默认按 preferred 推断——含 YaHei / Han / Sans / 黑体 / 宋体
        # 一律走中文回退池；否则走等宽池
        name = (preferred or "").lower()
        if any(k in name for k in ("yahei", "han", "sans", "黑", "宋", "pingfang",
                                   "noto", "simsun", "yahei ui", "微软", "雅黑")):
            candidates.extend(_CN_FONT_CANDIDATES)
        elif any(k in name for k in ("mono", "consolas", "code", "menlo",
                                     "courier", "console", "等宽")):
            candidates.extend(_MONO_FONT_CANDIDATES)
        else:
            # 通用 UI 字体：先 YaHei 再 Segoe UI 再 Arial
            candidates.extend(["Microsoft YaHei UI", "Microsoft YaHei",
                               "Segoe UI", "Arial"])
    candidates.append(default)

    families = _list_font_families()
    for c in candidates:
        if c in families:
            return c
    # 实在找不到返回兜底（tkinter 不会崩，会用系统默认渲染）
    return default


# ==================== 自检支持 ====================

# 在用户字体目录里注册 YaHei UI 替身
# Win10 1703+ 自带 msyh.ttc (Microsoft YaHei)，从里复制一份命名为
# "Microsoft YaHei UI" 注册到当前用户字体目录，程序和 Windows 都能正常识别
_YAHEI_UI_PROXY_DIR = None
_YAHEI_UI_PROXY_NAME = "Microsoft YaHei UI"


def _install_yahei_ui_proxy():
    """若系统缺少 Microsoft YaHei UI，则从系统 msyh.ttc 复制一份作为替身安装。

    触发条件：YaHei UI 缺失但 msyh.ttc 存在（Ghost 精简系统、英文系统未装中文 UI 字体等）

    Returns:
        (success: bool, message: str)
    """
    global _YAHEI_UI_PROXY_DIR
    try:
        # 1) 找 msyh.ttc
        candidates = [
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts", "msyh.ttc"),
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts", "msyh.ttf"),
        ]
        src = next((p for p in candidates if os.path.isfile(p)), None)
        if not src:
            return False, "系统未找到 msyh.ttc / msyh.ttf，无法生成 YaHei UI 替身"

        # 2) 用户字体目录（不需要管理员权限）
        font_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                                "Microsoft", "Windows", "Fonts")
        if not os.path.isdir(font_dir):
            os.makedirs(font_dir, exist_ok=True)

        # 3) 目标文件
        dst = os.path.join(font_dir, "msyhui.ttc")
        if not os.path.isfile(dst):
            shutil.copy2(src, dst)

        # 4) 写注册表（HKEY_CURRENT_USER\Software\Microsoft\Windows NT\CurrentVersion\Fonts）
        #    不需要管理员权限；写入后 Windows 立即能识别
        reg_key = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_key, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "Microsoft YaHei UI (TrueType)", 0,
                              winreg.REG_SZ, "msyhui.ttc")
        _YAHEI_UI_PROXY_DIR = font_dir

        # 5) 通知所有顶层窗口字体变更（关键！）
        #    不发 WM_FONTCHANGE，tkinter font.families() 不会重新枚举，
        #    当前进程会一直认为 YaHei UI 缺失
        try:
            HWND_BROADCAST = 0xFFFF
            WM_FONTCHANGE = 0x001D
            ctypes.windll.user32.SendMessageW(HWND_BROADCAST, WM_FONTCHANGE, 0, 0)
        except Exception:
            pass

        return True, f"已从 msyh.ttc 生成 YaHei UI 替身 → {dst}"
    except Exception as e:
        return False, f"生成 YaHei UI 替身失败: {e}"


def check_fonts():
    """检查关键字体的可用性。

    智能处理：若 Microsoft YaHei UI 缺失但 msyh.ttc 存在 → 自动从 msyh.ttc
    生成 YaHei UI 替身并注册到当前用户字体目录，之后 Windows 和 tkinter
    都能正常识别 "Microsoft YaHei UI"。

    Returns:
        list of (name, available, fallback_used, message) tuples
    """
    must_have = [
        ("Microsoft YaHei UI", "Win10 1703+ 中文 UI 字体"),
        ("Microsoft YaHei",    "Vista+ 中文 UI 字体（YaHei UI 缺失时回退）"),
        ("Consolas",           "Vista+ 等宽字体（日志/代码）"),
        ("Segoe UI",           "Win Vista+ 默认英文 UI 字体"),
    ]

    # 先扫描一遍，刷新 tkinter 字体缓存
    _refresh_font_cache()

    results = []
    for name, desc in must_have:
        avail = is_font_available(name)
        message = ""
        fallback = ""

        if not avail and "YaHei UI" in name:
            # 智能修复：尝试生成替身
            ok, msg = _install_yahei_ui_proxy()
            if ok:
                # 重新刷新缓存，让 tkinter 重新枚举
                _refresh_font_cache()
                avail = is_font_available(name)
                if avail:
                    message = "已自动生成替身"
                    fallback = "msyh.ttc → msyhui.ttc"
            else:
                fallback = pick_font(name)
                message = msg
        elif not avail:
            if "YaHei" in name:
                fallback = pick_font(name)
            elif name == "Consolas":
                fallback = pick_font(name, _MONO_FONT_CANDIDATES)
            elif name == "Segoe UI":
                fallback = "Arial"  # Arial 所有 Win 都有

        results.append((name, avail, desc, fallback, message))
    return results


if __name__ == "__main__":
    # 命令行独立运行
    print("=== 字体可用性检测 ===")
    r = tk.Tk(); r.withdraw()
    print(f"系统字体数: {len(_list_font_families())}")
    for name, avail, desc, fb, msg in check_fonts():
        mark = "✓" if avail else "✗"
        line = f"{mark} {name:30s}  {desc}"
        if not avail and fb:
            line += f"  → 回退: {fb}"
        if msg:
            line += f"  [{msg}]"
        print(line)
    r.destroy()
