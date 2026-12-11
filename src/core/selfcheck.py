# -*- coding: utf-8 -*-
"""启动自检模块：程序启动时校验运行环境与关键依赖，确保各项功能可用。

设计原则：
  - 不依赖 GUI，可在无界面环境单独运行（python -c "from core.selfcheck import run_selfcheck; ..."）
  - 任何单项检查异常都不会中断整体自检
  - 返回结构化的 CheckResult 列表，供主程序记录日志或弹窗提示

严重级别：
  OK    —— 正常
  WARN  —— 警告：部分功能受限，但程序可运行（如未提权、无 N 卡）
  ERROR —— 错误：关键功能不可用，程序可能无法正常工作
"""
import importlib
import sys
import struct
import winreg

from core.utils import is_admin, run_cmd, run_ps, log
from core import compat


# ==================== 检查项结果 ====================
class CheckResult:
    __slots__ = ("category", "name", "severity", "message", "detail", "silent")

    def __init__(self, category, name, severity, message, detail="", silent=False):
        self.category = category      # 分组：运行环境 / 权限 / 依赖 / 系统 / 可选
        self.name = name              # 检查项名称
        self.severity = severity      # ok / warn / error
        self.message = message        # 一句话结论
        self.detail = detail          # 补充信息（可多行）
        self.silent = silent          # True = 不进弹窗（如字体缺失但有回退）

    def __repr__(self):
        return f"[{self.severity.upper()}] {self.category}/{self.name}: {self.message}"


# ==================== 各检查项 ====================
def _check_python():
    v = sys.version_info
    if v[:2] < (3, 10):
        return CheckResult("运行环境", "Python 版本", "error",
                           f"Python {v[0]}.{v[1]} 过低，无法运行",
                           "UKK优化需要 Python 3.10+（当前技术栈为 3.13）。")
    if v[:2] < (3, 13):
        return CheckResult("运行环境", "Python 版本", "warn",
                           f"Python {v[0]}.{v[1]}.{v[2]} 非推荐版本",
                           "当前技术栈为 Python 3.13，低版本可能存在兼容风险。")
    return CheckResult("运行环境", "Python 版本", "ok",
                       f"Python {v[0]}.{v[1]}.{v[2]}")


def _check_core_modules():
    mods = ["utils", "cleaner", "performance", "network",
            "privacy", "nvidia", "sysinfo", "backup", "compat"]
    failed = []
    for m in mods:
        try:
            importlib.import_module(f"core.{m}")
        except Exception as e:
            failed.append(f"core.{m}: {e}")
    if failed:
        return CheckResult("运行环境", "核心模块", "error",
                           f"{len(failed)} 个核心模块导入失败", "\n".join(failed))
    return CheckResult("运行环境", "核心模块", "ok",
                       f"{len(mods)} 个核心模块全部导入成功")


def _check_admin():
    if is_admin():
        return CheckResult("权限", "管理员权限", "ok", "已以管理员身份运行")
    return CheckResult("权限", "管理员权限", "warn",
                       "未以管理员身份运行",
                       "注册表 / 服务 / 电源计划等功能将失败；程序会自动尝试 UAC 提权。")


def _check_powershell():
    ok, out = run_ps("1", timeout=15)
    if ok:
        return CheckResult("依赖", "PowerShell", "ok", "PowerShell 命令执行正常")
    return CheckResult("依赖", "PowerShell", "error",
                       "PowerShell 不可用，网络 / 硬件检测等功能将失败", out)


def _check_cmd():
    ok, out = run_cmd("echo KUU_OK", timeout=15)
    if ok and "KUU_OK" in out:
        return CheckResult("依赖", "系统命令", "ok", "系统命令执行正常")
    return CheckResult("依赖", "系统命令", "error",
                       "系统命令执行失败，清理 / 优化等功能将受影响", out)


def _check_registry():
    # 仅读取 HKLM 系统键，验证注册表访问能力（写入依赖管理员）
    try:
        from core.utils import reg_get
        val = reg_get(winreg.HKEY_LOCAL_MACHINE,
                      r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
                      "CurrentBuildNumber")
        if val is None:
            raise ValueError("返回值空")
        return CheckResult("依赖", "注册表访问", "ok", "系统注册表可读")
    except Exception as e:
        return CheckResult("依赖", "注册表访问", "warn",
                           "系统注册表读取受限", str(e))


def _check_windows():
    try:
        info = compat.get_windows_version()
        if info["build"] < 10240:
            return CheckResult("系统", "Windows 版本", "warn",
                               "非 Windows 10/11，部分功能可能不可用", info["display"])
        return CheckResult("系统", "Windows 版本", "ok", info["display"])
    except Exception as e:
        return CheckResult("系统", "Windows 版本", "warn",
                           "无法识别 Windows 版本", str(e))


def _check_nvidia_smi():
    try:
        from core import nvidia
        smi = nvidia._get_smi()
        if smi:
            return CheckResult("可选", "NVIDIA-SMI", "ok", "nvidia-smi 可用")
        return CheckResult("可选", "NVIDIA-SMI", "warn",
                           "未检测到 nvidia-smi，NVIDIA 监控 / 调优功能不可用",
                           "无 NVIDIA 显卡或未安装驱动（不影响其他功能）。")
    except Exception as e:
        return CheckResult("可选", "NVIDIA-SMI", "warn", "NVIDIA 检测异常", str(e))


def _check_network_info():
    """检查活动网卡（IP 已启用）信息能否读取；走 PowerShell，约 1-2 秒。"""
    try:
        from core import sysinfo
        adapters = sysinfo.get_network_info()
        if adapters:
            desc = adapters[0].get("description") or "活动网卡"
            return CheckResult("可选", "网卡信息", "ok",
                               f"已读取活动网卡：{desc}")
        return CheckResult("可选", "网卡信息", "warn",
                           "未检测到活动网卡（IP 已启用）",
                           "网络优化页的 IP / 网关 / DNS / MAC 将显示为空。")
    except Exception as e:
        return CheckResult("可选", "网卡信息", "warn",
                           "网卡信息读取失败", str(e))


def _check_feature_compat():
    """只检测"同系统内降级"（如 Win10 1803+ 才有卓越性能电源计划）；
    跨系统不兼容（Win10 上 Win11 专属功能）算正常，不计入警告。"""
    try:
        # only_downgrade=True：Win10 上 Win11 功能不报警，跨系统差异是设计预期
        unsupported = [(f, r) for f, s, r in compat.check_all_features(only_downgrade=True)
                       if not s]
        if unsupported:
            # 中文名映射，弹窗里让用户能直接看明白是哪几项不可用
            zh = {
                "game_mode": "游戏模式",
                "game_dvr": "游戏 DVR",
                "gpu_scheduling": "GPU 硬件加速调度",
                "doh": "DNS-over-HTTPS",
                "telemetry_enhanced": "增强遥测",
                "cortana_web_search": "Cortana 网络搜索",
                "activity_history": "活动历史",
                "cloud_sync": "云同步",
                "transparency": "透明效果",
                "fast_startup": "快速启动",
                "ntfs_last_access": "NTFS 最后访问时间",
                "network_throttling": "网络限流",
                "core_parking": "核心停放",
                "ultimate_performance": "卓越性能电源计划",
                "delivery_optimization": "传递优化",
                "win11_widgets": "Win11 小组件",
                "win11_taskbar_align": "Win11 任务栏居中",
                "win11_explorer_tabs": "Win11 资源管理器标签页",
                "win11_24h2_widgets": "Win11 24H2 新版小组件",
            }
            lines = [f"  · {zh.get(f, f)}：{r}" for f, r in unsupported]
            return CheckResult("系统", "功能兼容性", "warn",
                               f"{len(unsupported)} 项功能在当前系统不可用",
                               "\n".join(lines))
        return CheckResult("系统", "功能兼容性", "ok", "所有功能均适配当前系统")
    except Exception as e:
        return CheckResult("系统", "功能兼容性", "warn", "功能兼容性检查失败", str(e))


def _check_python_bitness():
    """检查 Python 解释器位数，必须是 64 位"""
    bits = struct.calcsize("P") * 8
    if bits == 64:
        return CheckResult("运行环境", "Python 位数", "ok", f"64-bit (推荐)")
    return CheckResult("运行环境", "Python 位数", "error",
                       f"{bits}-bit Python 不受支持",
                       "必须使用 64-bit Python（pyinstaller 打包版本与系统要求一致）。")


def _check_dpi_awareness():
    """检查当前进程 DPI 感知模式。系统级有效，per-monitor V2 优先。"""
    try:
        import ctypes
        awareness = ctypes.c_int()
        rc = ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(awareness))
        # 0=unaware, 1=system, 2=per-monitor V1, 3=per-monitor V2
        # shcore 仅在 Win8.1+ 存在；Win10/11 全部支持
        if rc != 0:
            return CheckResult("系统", "DPI 感知", "warn",
                               "无法读取 DPI 感知模式（API 不可用）",
                               f"shcore.GetProcessDpiAwareness 返回 {rc}")
        mapping = {0: "DPI Unaware", 1: "System DPI", 2: "Per-Monitor V1", 3: "Per-Monitor V2"}
        label = mapping.get(awareness.value, f"未知({awareness.value})")
        if awareness.value == 0:
            return CheckResult("系统", "DPI 感知", "warn",
                               "DPI Unaware（界面可能模糊）",
                               "建议在 _enable_dpi_awareness 中正确启用。")
        return CheckResult("系统", "DPI 感知", "ok", f"{label}（界面清晰）")
    except AttributeError:
        # shcore 不存在（极老的 Win8.0），fallback 到 SetProcessDPIAware
        return CheckResult("系统", "DPI 感知", "ok",
                           "System DPI 模式（SetProcessDPIAware）",
                           "Win8.0 走 fallback，UI 缩放正常。")
    except Exception as e:
        return CheckResult("系统", "DPI 感知", "warn", "DPI 检测失败", str(e))


def _check_dwm_compositing():
    """检查 DWM 合成器是否启用。Win10/11 桌面版始终启用；
    Win Server Core / Nano Server 可能没有 DWM。"""
    try:
        import ctypes
        enabled = ctypes.c_int()
        rc = ctypes.windll.dwmapi.DwmIsCompositionEnabled(ctypes.byref(enabled))
        if rc != 0:
            return CheckResult("系统", "DWM 合成器", "warn",
                               "DwmIsCompositionEnabled 调用失败",
                               f"返回码 {rc}（不影响功能，仅影响视觉效果）")
        if enabled.value:
            return CheckResult("系统", "DWM 合成器", "ok", "已启用（动画/磨砂效果可用）")
        return CheckResult("系统", "DWM 合成器", "warn",
                           "DWM 未启用（系统基础版 / Server Core）",
                           "无 Aero/磨砂/动画，窗口拖动和阴影会消失，但功能不受影响。")
    except Exception as e:
        return CheckResult("系统", "DWM 合成器", "warn", "DWM 检测失败", str(e))


# 检查项注册表（顺序即为展示顺序）
ALL_CHECKS = [
    _check_python,
    _check_python_bitness,
    _check_core_modules,
    _check_admin,
    _check_powershell,
    _check_cmd,
    _check_registry,
    _check_windows,
    _check_dpi_awareness,
    _check_dwm_compositing,
    _check_nvidia_smi,
    _check_network_info,
    _check_feature_compat,
]


# ==================== 对外接口 ====================
def run_selfcheck():
    """执行全部自检，返回 CheckResult 列表。单项异常不中断整体。"""
    results = []
    for fn in ALL_CHECKS:
        try:
            r = fn()
            if r is not None:
                results.append(r)
        except Exception as e:
            results.append(CheckResult("自检", fn.__name__, "error",
                                       "检查项执行异常", str(e)))
    return results


def summarize(results):
    """汇总结果，返回 (overall, ok, warn, error)"""
    ok = warn = error = 0
    for r in results:
        if r.severity == "error":
            error += 1
        elif r.severity == "warn":
            warn += 1
        else:
            ok += 1
    overall = "error" if error else ("warn" if warn else "ok")
    return overall, ok, warn, error


def format_report(results):
    """生成可读文本报告（用于日志 / 弹窗）"""
    mark = {"ok": "✓", "warn": "!", "error": "✗"}
    lines = []
    for r in results:
        lines.append(f"{mark.get(r.severity, '?')} [{r.category}] {r.name}: {r.message}")
        if r.detail:
            for d in r.detail.splitlines():
                lines.append(f"      {d}")
    return "\n".join(lines)


# ==================== 功能自检（各功能模块核心只读接口，后台线程安全） ====================
def _fc(name, fn, ok_msg, require_data=False):
    """包装功能自检：不抛异常即为 ok；require_data=True 时数据为空判为 warn。"""
    try:
        r = fn()
    except Exception as e:
        return CheckResult("功能", name, "error", f"调用失败：{e}")
    if require_data and not r:
        return CheckResult("功能", name, "warn", "未获取到数据")
    return CheckResult("功能", name, "ok", ok_msg)


def _check_fn_sysinfo():
    from core import sysinfo
    return _fc("系统信息", sysinfo.get_os_info, "系统信息采集可用", require_data=True)


def _check_fn_processes():
    from core import processes
    return _fc("进程管理", processes.list_processes, "进程枚举可用", require_data=True)


def _check_fn_ctxmenu():
    from core import ctxmenu
    return _fc("右键菜单", ctxmenu.list_handlers, "右键菜单枚举可用")


def _check_fn_appx():
    from core import appx
    return _fc("应用卸载", appx.list_appx, "UWP 应用枚举可用")


def _check_fn_bigfiles():
    from core import bigfiles
    return _fc("大文件", bigfiles.list_drives, "磁盘枚举可用", require_data=True)


def _check_fn_shred():
    from core import backup
    return _fc("文件粉碎", backup.get_backup_summary, "备份仓库可用（粉碎前快照）")


def _check_fn_cleaner():
    from core import cleaner
    return _fc("垃圾清理", cleaner.scan_user_temp, "临时文件扫描可用")


def _check_fn_network():
    from core import network
    return _fc("网络优化", network.get_adapter_info, "网卡信息读取可用")


def _check_fn_nvidia():
    from core import nvidia
    return _fc("显卡优化", nvidia.detect_gpu, "NVIDIA 检测可用")


def _check_fn_performance():
    from core import performance
    return _fc("性能优化", performance.memory_status, "性能数据读取可用")


def _check_fn_startup():
    from core import performance
    return _fc("启动项管理", performance.list_startup, "启动项枚举可用")


def _check_fn_schedule():
    from core import schedule
    return _fc("定时清理", schedule.is_enabled, "计划任务读取可用")


def _check_fn_privacy():
    from core import privacy
    return _fc("隐私保护", privacy.get_safe_keys, "隐私项读取可用")


def _check_fn_backup():
    from core import backup
    return _fc("备份还原", backup.get_backup_summary, "备份仓库读取可用")


# 功能自检注册表（不含任何 Tk/tkinter 检查，可在后台线程执行）
FUNCTION_CHECKS = [
    _check_fn_sysinfo,
    _check_fn_processes,
    _check_fn_ctxmenu,
    _check_fn_appx,
    _check_fn_bigfiles,
    _check_fn_shred,
    _check_fn_cleaner,
    _check_fn_network,
    _check_fn_nvidia,
    _check_fn_performance,
    _check_fn_startup,
    _check_fn_schedule,
    _check_fn_privacy,
    _check_fn_backup,
]


def run_function_checks():
    """执行全部功能自检，返回 CheckResult 列表。可在后台线程调用。"""
    results = []
    for fn in FUNCTION_CHECKS:
        try:
            r = fn()
            if r is not None:
                results.append(r)
        except Exception as e:
            results.append(CheckResult("功能", fn.__name__, "error",
                                       "检查项执行异常", str(e)))
    return results


if __name__ == "__main__":
    # 命令行独立运行：python -m core.selfcheck
    res = run_selfcheck()
    overall, ok, warn, error = summarize(res)
    print(format_report(res))
    print(f"\n总体: {overall.upper()}  |  正常 {ok}  警告 {warn}  错误 {error}")
    sys.exit(1 if error else 0)
