# -*- coding: utf-8 -*-
"""GUI 相关运行环境自检：tkinter 可用性 / Tcl-Tk 版本 / 字体可用性。

这些检查依赖 tkinter，按架构约束（core 为纯数据层，不得引用 Tk）放在 ui 层，
由 main.py 在主线程启动阶段与 core.selfcheck 的结果合并执行并写入日志。
"""
import tkinter
import tkinter.ttk

from core.selfcheck import CheckResult
from ui import font_compat


def check_tkinter():
    try:
        import tkinter  # noqa
        import tkinter.ttk  # noqa
        return CheckResult("运行环境", "GUI 库 tkinter", "ok", "tkinter / ttk 可用")
    except Exception as e:
        return CheckResult("运行环境", "GUI 库 tkinter", "error",
                           "tkinter 不可用，界面无法启动", str(e))


def check_tcl_tk_version():
    """检查 Tcl/Tk 版本（读解释器常量，不再新建 Tk 根窗口）。

    自检运行时界面早已就绪，Tk 可用性已被证明；新建 Tk() 既费时
    （数百毫秒）又必须占主线程，与「启动自检不卡界面」的目标冲突。
    """
    try:
        if tkinter.TkVersion < 8.6:
            return CheckResult("运行环境", "Tcl/Tk 版本", "warn",
                               f"Tcl {tkinter.TclVersion} / Tk {tkinter.TkVersion} 较旧",
                               "Tk 8.6+ 才有 PanedWindow.opaqueresize 等现代特性。")
        return CheckResult("运行环境", "Tcl/Tk 版本", "ok",
                           f"Tcl {tkinter.TclVersion} / Tk {tkinter.TkVersion}")
    except Exception as e:
        return CheckResult("运行环境", "Tcl/Tk 版本", "error",
                           "无法读取 Tcl/Tk 版本", str(e))


def check_fonts():
    """检查关键 UI / 等宽字体可用性。
    YaHei UI 缺失会先尝试智能修复（从 msyh.ttc 复制替身）；修复后仍缺才 silent warn。
    其他字体缺但有回退 → silent。
    全缺且无回退 → warn。
    """
    try:
        results = font_compat.check_fonts()  # 5-tuple: (name, avail, desc, fallback, message)
        missing = [(n, fb) for n, avail, _, fb, _ in results if not avail]
        if not missing:
            return CheckResult("依赖", "字体", "ok", "所有关键字体均可用")
        detail = []
        any_proxy = False
        for n, avail, desc, fb, msg in results:
            if avail:
                mark = "✓"
            elif fb:
                mark = f"✗→{fb}"
            else:
                mark = "✗"
            if msg and "替身" in msg:
                any_proxy = True
            detail.append(f"{mark} {n}  ({desc})" + (f"  [{msg}]" if msg else ""))
        # 全部能找到回退 → silent（不弹窗，仅日志——但日志也会过滤 silent）
        if all(fb for _, fb in missing):
            return CheckResult("依赖", "字体", "warn",
                               f"{len(missing)} 项缺失但有回退"
                               f"{'（含自动替身）' if any_proxy else ''}",
                               "\n".join(detail), silent=True)
        # 有回退不全 → warn（要告诉用户）
        return CheckResult("依赖", "字体", "warn",
                           f"{len(missing)} 项字体缺失", "\n".join(detail))
    except Exception as e:
        return CheckResult("依赖", "字体", "warn", "字体检测失败", str(e))


# 检查项注册表（顺序即为展示顺序）
GUI_CHECKS = [check_tkinter, check_tcl_tk_version, check_fonts]


def run_gui_checks():
    """执行全部 GUI 环境自检，返回 CheckResult 列表。

    字体检查会枚举字体家族（需 Tk 根窗口），应在主线程调用；
    其余两项只读解释器常量/模块，无 Tk 依赖。
    """
    results = []
    for fn in GUI_CHECKS:
        try:
            r = fn()
            if r is not None:
                results.append(r)
        except Exception as e:
            results.append(CheckResult("自检", fn.__name__, "error",
                                       "检查项执行异常", str(e)))
    return results