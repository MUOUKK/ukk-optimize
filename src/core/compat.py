# -*- coding: utf-8 -*-
"""Windows 版本兼容性检测模块。

支持检测：
  - Windows 版本（10 / 11）
  - 构建号（用于判断功能可用性）
  - 系统版本（家庭版 / 专业版 / 企业版 / 教育版等）
  - 架构（x64 / ARM64）

提供功能兼容性检查接口，确保不支持的版本上优雅降级或提示。
"""
import ctypes
import os
import platform
import winreg
from core.utils import run_cmd, run_ps, log


def get_windows_version():
    """获取 Windows 版本信息
    返回 dict: {
        "major": 主版本号 (10),
        "build": 构建号 (如 19045, 22631),
        "is_win11": 是否 Windows 11,
        "edition": 版本名称 (如 "Professional"),
        "arch": 架构 (如 "x64", "ARM64"),
        "display": 显示字符串 (如 "Windows 11 专业版 23H2 (Build 22631)"),
    }
    """
    info = {
        "major": 10,
        "build": 0,
        "is_win11": False,
        "edition": "Unknown",
        "arch": "x64",
        "display": "Windows",
    }

    # 获取构建号
    try:
        info["build"] = sys_get_build_number()
    except Exception:
        pass

    # Windows 11 判断：构建号 >= 22000
    info["is_win11"] = info["build"] >= 22000

    # 获取版本名称
    try:
        info["edition"] = get_edition()
    except Exception:
        pass

    # 获取架构
    try:
        machine = platform.machine().lower()
        if machine in ("amd64", "x86_64"):
            info["arch"] = "x64"
        elif machine in ("arm64", "aarch64"):
            info["arch"] = "ARM64"
        else:
            info["arch"] = machine
    except Exception:
        pass

    # 构建显示字符串
    win_name = "Windows 11" if info["is_win11"] else "Windows 10"
    info["display"] = f"{win_name} {info['edition']} (Build {info['build']})"
    return info


def sys_get_build_number():
    """从注册表获取当前 Windows 构建号"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            val, _ = winreg.QueryValueEx(k, "CurrentBuildNumber")
            return int(val)
    except Exception:
        try:
            ver = sys.getwindowsversion()
            return ver.build
        except Exception:
            return 0


def get_edition():
    """获取 Windows 版本（家庭版/专业版等）"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            val, _ = winreg.QueryValueEx(k, "EditionID")
            edition_map = {
                "Core": "家庭版",
                "CoreN": "家庭版 (N)",
                "CoreSingleLanguage": "家庭单语言版",
                "CoreCountrySpecific": "家庭中文版",
                "Professional": "专业版",
                "ProfessionalN": "专业版 (N)",
                "Enterprise": "企业版",
                "EnterpriseN": "企业版 (N)",
                "Education": "教育版",
                "EducationN": "教育版 (N)",
                "ProForWorkstations": "专业工作站版",
                "EnterpriseG": "企业 G 版",
                "ServerRdsh": "服务器版",
            }
            return edition_map.get(val, val)
    except Exception:
        return "Unknown"


# ==================== 功能兼容性检查 ====================

# 各功能最低支持的构建号
# Windows 10 版本对应的构建号：
#   1507 = 10240, 1511 = 10586, 1607 = 14393, 1703 = 15063, 1709 = 16299
#   1803 = 17134, 1809 = 17763, 1903 = 18362, 1909 = 18363
#   2004 = 19041, 20H2 = 19042, 21H1 = 19043, 21H2 = 19044, 22H2 = 19045
# Windows 11: 21H2 = 22000, 22H2 = 22621, 23H2 = 22631, 24H2 = 26100, 25H2 = 26200

FEATURE_MIN_BUILD = {
    "game_mode": 15063,           # Win10 1703+
    "game_dvr": 14393,            # Win10 1607+
    "gpu_scheduling": 19041,      # Win10 2004+ (需要硬件支持)
    "doh": 19041,                 # Win10 2004+
    "telemetry_enhanced": 14393,  # Win10 1607+ (增强遥测)
    "cortana_web_search": 14393,  # Win10 1607+
    "activity_history": 16299,    # Win10 1709+
    "cloud_sync": 14393,          # Win10 1607+
    "transparency": 10240,        # All Win10+
    "fast_startup": 10240,        # All Win10+
    "ntfs_last_access": 16299,    # Win10 1709+
    "network_throttling": 10240,  # All Win10+
    "core_parking": 10240,        # All Win10+
    "ultimate_performance": 17134, # Win10 1803+
    "delivery_optimization": 10240, # All Win10+
    "win11_widgets": 22000,       # Win11 only
    "win11_taskbar_align": 22000, # Win11 only
    "win11_explorer_tabs": 22621, # Win11 22H2+
    "win11_24h2_widgets": 26100,  # Win11 24H2+ 新版小组件
}

# 仅限 Windows 11 的功能
WIN11_ONLY = {"win11_widgets", "win11_taskbar_align", "win11_explorer_tabs", "win11_24h2_widgets"}


def is_feature_supported(feature_name):
    """检查功能是否在当前系统版本上可用"""
    info = get_windows_version()
    min_build = FEATURE_MIN_BUILD.get(feature_name, 0)
    if min_build == 0:
        return True  # 未知功能默认支持

    if feature_name in WIN11_ONLY and not info["is_win11"]:
        return False

    return info["build"] >= min_build


def get_unsupported_reason(feature_name):
    """获取功能不支持的说明"""
    info = get_windows_version()
    min_build = FEATURE_MIN_BUILD.get(feature_name, 0)
    if feature_name in WIN11_ONLY and not info["is_win11"]:
        return f"此功能仅限 Windows 11（当前: {info['display']}）"
    if info["build"] < min_build:
        return f"此功能需要 Windows 构建号 {min_build} 或更高（当前: {info['build']}）"
    return ""


def check_all_features(only_downgrade=False):
    """检查所有功能的兼容性状态，返回 [(feature, supported, reason)]

    Args:
        only_downgrade: True 时只报告"同系统内降级"（如 Win10 上 1709+ 才有的功能），
                        跨系统（Win10 vs Win11）的不兼容算正常，不计入警告。
                        False 时全部报告。
    """
    results = []
    for feature in FEATURE_MIN_BUILD:
        if only_downgrade:
            # 跨系统不兼容：直接算支持（用户不会在 Win10 上点 Win11 功能按钮）
            info = get_windows_version()
            if feature in WIN11_ONLY and not info["is_win11"]:
                results.append((feature, True, ""))
                continue
        supported = is_feature_supported(feature)
        reason = "" if supported else get_unsupported_reason(feature)
        results.append((feature, supported, reason))
    return results


def safe_execute(feature_name, fn, *args, **kwargs):
    """安全执行：先检查功能兼容性，不支持则返回提示而非执行"""
    if not is_feature_supported(feature_name):
        reason = get_unsupported_reason(feature_name)
        log(f"⚠ 跳过 [{feature_name}]: {reason}", "WARN")
        return False, reason
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        log(f"⚠ 执行 [{feature_name}] 出错: {e}", "ERROR")
        return False, str(e)
