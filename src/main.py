# -*- coding: utf-8 -*-
"""UKK 优化 —— 入口

运行: python main.py
说明: 界面层为重写版本（原 main.py 源码已丢失，仅存字节码）；
      业务逻辑复用 core 包，未做改动。

⚠ core 接口的返回结构容易记错，务必以 core 源码为准：
    get_cpu_usage()       -> float (0~100)
    get_cpu_freq()        -> "3601 MHz"（**已含单位**，勿再拼 " MHz"）
    get_cpu_temp()        -> float | None
    get_memory_info()     -> {"total": int, "slots": [...]}（**无 used 字段**）
    get_runtime_status()  -> {"cpu","mem_load","mem_total","mem_used",
                              "uptime"（字符串，非秒数）…}
    get_process_count()   -> {"processes": str, "threads": str}（**字典**，非元组）
    get_battery_info()    -> {"charge","status","remaining"}｜无电池为空 dict
    get_disk_usage_list() -> [{"letter","total","used","free","pct"}]
    nvidia.gpu_metrics()  -> {"temperature","utilization","mem_used",…}

⚠ 性能：core 的多数接口各自启动一次 PowerShell（约 1~3 秒/次），
   串行采集一轮需 8~13 秒。因此这里拆成两条采集线程：
     - 快组（2 秒）：CPU 利用率、内存、磁盘 —— 均为 ctypes/PDH，亚秒级
     - 慢组（15 秒）：型号、频率、温度、GPU、网络、电池、进程数，
                     内部再用线程池并行（2 线程），温度传感器缺失时
                     降频为 6 轮一探（约 90 秒），避免每轮白跑 PowerShell
"""
import ctypes
import inspect
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

_HERE = os.path.dirname(os.path.abspath(__file__))
# 崩溃取证：windowed 打包下 stdout/stderr 为 None，任何输出都无声丢失；
# 且部分机器 WER 被禁用，原生崩溃不留任何记录。统一落盘 logs/crash_trace.log：
#   - faulthandler：捕获 SIGSEGV/SIGABRT 等原生错误，打印全部线程回溯
#   - stderr 重定向：Tk 回调异常（_report_exception）落盘
#   - atexit 标记：正常退出留标记；无标记即"无声死亡"，可据此区分
try:
    os.makedirs(os.path.join(_HERE, "logs"), exist_ok=True)
    _trace = open(os.path.join(_HERE, "logs", "crash_trace.log"), "a",
                  encoding="utf-8", buffering=1)
    _trace.write(f"\n===== 启动 {time.strftime('%Y-%m-%d %H:%M:%S')}"
                 f" pid={os.getpid()} =====\n")
    import faulthandler
    faulthandler.enable(file=_trace, all_threads=True)
    if sys.stdout is None:
        sys.stdout = _trace
    if sys.stderr is None:
        sys.stderr = _trace
    import atexit
    atexit.register(lambda: _trace.write(
        f"===== 正常退出 {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n"))
except Exception:
    pass
# 项目自带的第三方依赖（Pillow —— 抗锯齿渲染用）。
# 装在此处而非全局环境，使程序自包含、无需预装。
_LIBS = os.path.join(_HERE, "libs")
if os.path.isdir(_LIBS) and _LIBS not in sys.path:
    sys.path.insert(0, _LIBS)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from ui import shell as shell_mod          # noqa: E402
from ui import theme as T                  # noqa: E402
from ui.pages import (appx, backup, bigfiles, clean, ctxmenu, dashboard, keyboard, network, nv,   # noqa: E402
                      one, perf, priv, processes, recover, service, settings, shred, startup, sysinfo)

# 页面注册表：page_id -> 绘制函数(surface, ox, oy, w, h) -> 内容高度
PAGES = {
    "dash": dashboard.draw,
    "clean": clean.draw,
    "one": one.draw,
    "perf": perf.draw,
    "startup": startup.draw,
    "service": service.draw,
    "net": network.draw,
    "nv": nv.draw,
    "priv": priv.draw,
    "backup": backup.draw,
    "kbd": keyboard.draw,
    "bigfiles": bigfiles.draw,
    "processes": processes.draw,
    "recover": recover.draw,
    "shred": shred.draw,
    "ctxmenu": ctxmenu.draw,
    "appx": appx.draw,
    "sys": sysinfo.draw,
    "settings": settings.draw,
}

FAST_INTERVAL = 2.0        # 快组采集周期（秒）
SLOW_INTERVAL = 15.0       # 慢组采集周期（秒）
HIST_LEN = 24              # 折线历史点数（快组 24 点 ≈ 48 秒窗口）


def enable_dpi_awareness():
    """高分屏下避免界面发虚；同时使 Tk 坐标等于物理像素（截图自检依赖此点）"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)      # PER_MONITOR_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def _gpu_probe():
    """GPU 探测（供慢组并行调用），无 NVIDIA 显卡时返回 None"""
    from core import nvidia
    ok, _ = nvidia.detect_gpu()
    if not ok:
        return None
    return nvidia.gpu_metrics() or {}


# ---------------------------------------------------------------- 数据采集
class DataHub:
    """后台采集硬件数据；主线程只读取快照，避免界面卡顿"""

    def __init__(self, log):
        self.log = log
        self._lock = threading.Lock()
        self._stop = False
        self._hist_init = set()          # 记录哪些历史序列已用当前值铺满
        self._temp_suppress = {}         # 温度键 → 剩余跳过轮数（传感器缺失降频）
        self.snap = {
            "cpu": "--", "cpu_cap": "", "cpu_color": T.ACCENT,
            "cpu_hist": [0.0] * HIST_LEN,
            "ctemp": "--", "ctemp_state": None, "ctemp_cap": "CPU 封装温度",
            "ctemp_hist": [0.0] * HIST_LEN,
            "gutil": "--", "gmem_cap": "正在检测显卡…",
            "gfan": "--", "gclock": "--", "gpower": "--",
            "gutil_hist": [0.0] * HIST_LEN,
            "gtemp": "--", "gtemp_state": None, "gtemp_cap": "正在检测显卡…",
            "gtemp_hist": [0.0] * HIST_LEN,
            "stemp": "--", "stemp_cap": "正在读取硬盘…", "stemp_state": None,
            "stemp_hist": [0.0] * HIST_LEN,
            "mem": "--", "mem_cap": "", "btemp": None,
            "mem_hist": [0.0] * HIST_LEN,
            "disk": [], "stat": {},
            "ready": False, "stat_ready": False,
        }

    def _push_hist(self, key, value, clamp=True):
        """把最新值追加进历史序列（默认按 0..1 刻画百分比指标）。

        首次记录时用当前值铺满整条序列 —— 否则折线会从 0 直线跳到当前值，
        看起来像"突然拔高"，而不是当前水平上下的自然波动。
        clamp=False 用于本身就有量纲的序列（如网络速率 MB/s），
        保留原始数值由展示层自行归一。
        """
        try:
            value = float(value)
            if clamp:
                value = max(0.0, min(1.0, value))
        except (TypeError, ValueError):
            return None
        with self._lock:
            hist = list(self.snap.get(key) or [])
            inited = key in self._hist_init
        if not inited or len(hist) != HIST_LEN:
            self._hist_init.add(key)
            return [value] * HIST_LEN
        return hist[1:] + [value]

    # -------------------------------------------------- 对外
    def start(self):
        threading.Thread(target=self._loop_fast, daemon=True).start()
        threading.Thread(target=self._loop_slow, daemon=True).start()

    def stop(self):
        """窗口关闭时由主线程调用，置停止标志让采集线程退出循环。

        若不显式停止，daemon 采集线程会在解释器 finalization 阶段仍在
        time.sleep 后重新获取 GIL，触发 PyEval_RestoreThread 致命错误。
        """
        self._stop = True

    def get(self):
        with self._lock:
            return dict(self.snap)

    def _commit(self, s):
        with self._lock:
            self.snap.update(s)

    def _merge_stat(self, updates, extras=None):
        """原子合并 stat：读-合并-写在同一把锁内完成。

        快/慢两个采集线程都向 snap["stat"] 写入各自的键。若像旧实现那样
        各自「先取快照再补键后整体写回」，中途另一线程提交的键会被后提交
        者用旧副本覆盖 —— 表现为网络速率等慢组键周期性丢失、卡片时而
        显示无数据。此处一次锁内完成读改写，任何方向都不再互相抹掉。
        """
        with self._lock:
            st = dict(self.snap.get("stat") or {})
            st.update(updates or {})
            self.snap["stat"] = st
            if extras:
                self.snap.update(extras)

    # -------------------------------------------------- 快组
    def _loop_fast(self):
        while not self._stop:
            try:
                self._collect_fast()
            except Exception as e:
                self.log(f"采集异常(快组): {type(e).__name__}: {e}", "WARN")
            time.sleep(FAST_INTERVAL)

    def _collect_fast(self):
        """CPU 利用率 / 内存 / 磁盘 —— 全部走 ctypes 或 PDH，亚秒级"""
        from core import sysinfo as si
        s = {}
        st_upd = {}

        try:
            u = si.get_cpu_usage()
            if u is not None:
                s["cpu"] = f"{u:.0f}"
                h = self._push_hist("cpu_hist", u / 100.0)
                if h:
                    s["cpu_hist"] = h
                s["cpu_color"] = (T.WARN if u >= 85 else
                                  T.OK if u < 40 else T.ACCENT)
        except Exception:
            pass

        try:
            rs = si.get_runtime_status() or {}
            mem_str = (rs.get("mem_load") or "").replace("%", "").strip()
            s["mem"] = mem_str or "—"
            s["mem_cap"] = f"{rs.get('mem_used', '—')} / {rs.get('mem_total', '—')}"
            try:
                h = self._push_hist("mem_hist", float(mem_str) / 100.0)
                if h:
                    s["mem_hist"] = h
            except ValueError:
                pass
            st_upd["开机时长"] = rs.get("uptime") or "—"
            st_upd["处理器核心"] = f"{os.cpu_count() or '—'} 线程"
            st_upd["物理内存"] = rs.get("mem_total") or "—"
        except Exception:
            pass

        try:
            s["disk"] = si.get_disk_usage_list() or []
        except Exception:
            pass

        if st_upd or s:
            self._merge_stat(st_upd, extras=s)

    # -------------------------------------------------- 慢组
    def _loop_slow(self):
        while not self._stop:
            try:
                self._collect_slow()
            except Exception as e:
                self.log(f"采集异常(慢组): {type(e).__name__}: {e}", "WARN")
            time.sleep(SLOW_INTERVAL)

    def _collect_slow(self):
        """型号 / 频率 / 温度 / GPU / 网络 / 电池 / 进程数

        这些接口都经由 PowerShell，串行需 8 秒以上；用线程池并行执行，
        整体耗时约为最慢单项（CPU 温度，最多尝试三种数据源）。
        """
        from core import sysinfo as si

        _MISS = object()     # 抑制哨兵：跳过采集轮，快照保留上次值
        _TEMP_JOBS = (("ctemp", si.get_cpu_temp),
                      ("stemp", si.get_storage_temp),
                      ("btemp", si.get_board_temp))
        res = {}
        for k, fn in _TEMP_JOBS:
            left = self._temp_suppress.get(k, 0)
            if left > 0:
                self._temp_suppress[k] = left - 1     # 抑制期：不提交采集
                res[k] = _MISS

        jobs = {
            "cpuinfo": si.get_cpu_info,
            "freq": si.get_cpu_freq,
            "proc": si.get_process_count,
            "net": si.get_network_quick,
            "netrate": si.get_network_rate,
            "bat": si.get_battery_info,
            "gpu": _gpu_probe,
        }
        for k, fn in _TEMP_JOBS:
            if k not in res:
                jobs[k] = fn
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            futs = {k: pool.submit(f) for k, f in jobs.items()}
            for k, fu in futs.items():
                try:
                    res[k] = fu.result(timeout=45)
                except Exception:
                    res[k] = None
        finally:
            pool.shutdown(wait=False)

        s = {}

        # ---- CPU 型号 + 频率（get_cpu_freq 返回值已含 "MHz"）
        try:
            info = res.get("cpuinfo") or {}
            name = (info.get("name") or "").strip()
            if name and name != "—":
                freq = (res.get("freq") or "").strip()
                s["cpu_cap"] = f"{name} @ {freq}" if freq and freq != "—" else name
        except Exception:
            pass

        # ---- CPU 温度（None 表示主板未暴露，属正常；缺失则降频一探）
        try:
            t = res.get("ctemp")
            if t is _MISS:
                pass                         # 抑制期：快照保留上次值
            elif t is None:
                self._temp_suppress["ctemp"] = 6
                s["ctemp"] = "N/A"
                s["ctemp_state"] = ("不支持", T.TEXT3, T.TAG_BG)
            else:
                self._temp_suppress["ctemp"] = 0
                s["ctemp"] = f"{t:.0f}"
                # 阈值 70°C：效果图中 70.6°C 标注为"偏热"
                s["ctemp_state"] = (("正常", T.OK, T.OK_BG) if t < 70
                                    else ("偏热", T.WARN, T.WARN_BG))
                h = self._push_hist("ctemp_hist", t / 100.0)
                if h:
                    s["ctemp_hist"] = h
        except Exception:
            pass

        # ---- GPU（键名为 temperature / utilization / mem_used / mem_total）
        try:
            m = res.get("gpu")
            if m:
                t = m.get("temperature")
                if t:
                    s["gtemp"] = f"{t:.0f}"
                    s["gtemp_state"] = (("正常", T.OK, T.OK_BG) if t < 70
                                        else ("偏热", T.WARN, T.WARN_BG))
                    h = self._push_hist("gtemp_hist", float(t) / 100.0)
                    if h:
                        s["gtemp_hist"] = h
                s["gtemp_cap"] = m.get("name") or "NVIDIA GPU"

                u = m.get("utilization")
                if u is not None:
                    s["gutil"] = f"{float(u):.0f}"
                    h = self._push_hist("gutil_hist", float(u) / 100.0)
                    if h:
                        s["gutil_hist"] = h

                mu, mt = m.get("mem_used"), m.get("mem_total")
                if mu and mt:
                    try:                       # 原始单位为 MiB
                        s["gmem_cap"] = (f"{float(mu) / 1024:.1f} GB"
                                         f" / {float(mt) / 1024:.1f} GB")
                    except (TypeError, ValueError):
                        s["gmem_cap"] = f"{mu} / {mt} MiB"

                fan = m.get("fan_speed")
                if fan and fan.isdigit():
                    s["gfan"] = f"{fan} %"
                clk = m.get("clock_gpu")
                if clk and clk.replace(".", "", 1).isdigit():
                    s["gclock"] = f"{clk} MHz"
                pwr = m.get("power_draw")
                if pwr and pwr.replace(".", "", 1).isdigit():
                    s["gpower"] = f"{pwr} W"
            else:
                s["gtemp"] = "N/A"
                s["gtemp_state"] = None
                s["gtemp_cap"] = "未检测到 NVIDIA 显卡"
                s["gutil"] = "N/A"
                s["gmem_cap"] = "未检测到 NVIDIA 显卡"
        except Exception:
            pass

        # ---- 硬盘温度：多块盘时取最热的一块（缺失降频一探）
        try:
            dt = res.get("stemp")
            if dt is _MISS:
                pass                         # 抑制期：快照保留上次值
            else:
                items = [i for i in ((dt or {}).get("items") or [])
                         if i.get("temp") is not None]
                if items:
                    self._temp_suppress["stemp"] = 0
                    hot = max(items, key=lambda i: i["temp"])
                    c = hot["temp"]
                    s["stemp"] = str(c)
                    name = hot.get("name") or "硬盘"
                    bus = hot.get("bus") or ""
                    s["stemp_cap"] = f"{name} · {bus}" if bus else name
                    s["stemp_state"] = (("正常", T.OK, T.OK_BG) if c < 55 else
                                        ("偏热", T.WARN, T.WARN_BG) if c < 70 else
                                        ("过热", T.DANGER, T.DANGER_BG))
                    h = self._push_hist("stemp_hist", c / 100.0)
                    if h:
                        s["stemp_hist"] = h
                else:
                    self._temp_suppress["stemp"] = 6
                    s["stemp"] = "N/A"
                    s["stemp_state"] = None
                    s["stemp_cap"] = "硬盘未上报温度"
        except Exception:
            pass

        # ---- 主板温度（ACPI 热区，系统接口；缺失降频一探）
        try:
            v = res.get("btemp")
            if v is _MISS:
                pass                         # 抑制期：快照保留上次值
            elif v is None:
                self._temp_suppress["btemp"] = 6
                s["btemp"] = None
            else:
                self._temp_suppress["btemp"] = 0
                s["btemp"] = v
        except Exception:
            pass

        # ---- 运行状态其余字段
        st_upd = {}
        try:
            st_upd["CPU 频率"] = res.get("freq") or "—"
            pc = res.get("proc") or {}
            st_upd["进程 / 线程"] = f"{pc.get('processes', '—')} / {pc.get('threads', '—')}"
            # 网络显示实时速率（效果图形式：↑ 上传 ↓ 下载）；无速率时回退到网卡名
            rate = res.get("netrate") or {}
            down, up = rate.get("down"), rate.get("up")
            if down is None and up is None:
                net = res.get("net") or {}
                st_upd["网络"] = (net.get("description") or "未检测到活动网卡")[:24]
            else:
                st_upd["网络"] = f"↑ {si.fmt_rate(up)}  ↓ {si.fmt_rate(down)}"
                st_upd["下行速率"] = si.fmt_rate(down)
                st_upd["上行速率"] = si.fmt_rate(up)
                try:
                    # 速率序列保留原始 MB/s 数值（不按 0..1 截断），
                    # 由展示层按序列最大值归一 —— 1 MB/s 以上即饱和成满高
                    h = self._push_hist("neth", (down or 0) / (1 << 20),
                                        clamp=False)
                    if h:
                        s["neth"] = h
                except Exception:
                    pass
            # 静态信息（与网络无关，无条件填充）
            bat = res.get("bat") or {}
            st_upd["电池"] = (f"{bat.get('charge', '—')} · {bat.get('status', '')}".strip(" ·")
                              if bat else "未检测到电池")
            s["stat_ready"] = True
        except Exception:
            pass

        s["ready"] = True
        self._merge_stat(st_upd, extras=s)


# ---------------------------------------------------------------- 主程序
# 各功能页模块 → 日志来源标签（对齐旧版「[来源]」样式）
_LOG_SRC = {
    "ui.pages.clean": "垃圾清理", "ui.pages.perf": "性能优化",
    "ui.pages.startup": "启动项", "ui.pages.service": "服务管理",
    "ui.pages.network": "网络优化", "ui.pages.priv": "隐私保护",
    "ui.pages.nv": "NVIDIA", "ui.pages.backup": "备份恢复",
    "ui.pages.sysinfo": "系统信息", "ui.pages.keyboard": "键盘测试",
    "ui.pages.dashboard": "仪表盘", "ui.pages.one": "一键优化",
    "ui.pages.bigfiles": "大文件", "ui.pages.processes": "进程管理",
    "ui.pages.shred": "文件粉碎", "ui.pages.ctxmenu": "右键菜单",
    "ui.pages.appx": "应用卸载", "ui.pages.settings": "设置",
}


def build_app():
    log_lines = []

    def log(msg, level="INFO", src=None):
        """写执行日志。src：来源标签（如「系统」「可选」「垃圾清理」），
        按调用方模块自动推断，也可显式传入。格式对齐旧版：
        [HH:MM:SS] [级别] [来源] 消息
        """
        if src is None:
            frame = inspect.currentframe().f_back
            mod = frame.f_globals.get("__name__", "") if frame else ""
            src = _LOG_SRC.get(mod)
        col = {"INFO": T.LOG_INFO, "OK": T.OK, "WARN": T.WARN,
               "ERROR": T.DANGER}.get(level, T.TEXT2)
        log_lines.append((time.strftime("[%H:%M:%S]"), level,
                          str(src) if src else "", str(msg), col))
        del log_lines[:-500]

    log("程序启动", "OK")
    log("正在执行启动自检…", "INFO")

    def run_boot_checks():
        """启动自检（简化性能版）

        耗时探测（模块自检、兼容性、功能自检，含 nvidia-smi）全部转入
        **后台线程**，启动后界面不再被自检冻结；主线程只保留 GUI 字体
        检查（字体枚举需 Tk 根窗口，约 0.3 秒量级）。
        简化点：去掉重复的第二次 nvidia-smi 查询（gpu_status），
        自检项已覆盖；Tcl/Tk 版本检查改读常量，不再新建 Tk 根窗口。
        """
        from ui import gui_checks
        try:
            gres = gui_checks.run_gui_checks()
        except Exception as e:
            log(f"GUI 自检失败: {e}", "WARN")
            gres = []
        for r in gres:
            if r.silent:
                continue
            lv = {"ok": "INFO", "warn": "WARN", "error": "ERROR"}.get(
                r.severity, "INFO")
            log(f"{r.name}：{r.message}", lv, src=r.category)
        app._boot_gui_done = True
        sp.set(0.62, "启动自检：环境与功能探测…")

        def run_heavy():
            from core import selfcheck
            try:
                results = selfcheck.run_selfcheck()
            except Exception as e:
                log(f"启动自检失败: {e}", "WARN")
                results = []
            ok_n = sum(1 for r in results if r.severity == "ok")
            warn_n = sum(1 for r in results if r.severity == "warn")
            err_n = sum(1 for r in results if r.severity == "error")
            log(f"启动自检完成：{ok_n} 项正常 / {warn_n} 项警告 / {err_n} 项不可用",
                "WARN" if (warn_n or err_n) else "OK")
            for r in results:
                if r.silent:
                    continue
                lv = {"ok": "INFO", "warn": "WARN", "error": "ERROR"}.get(
                    r.severity, "INFO")
                if r.name == "DPI 感知":
                    # 程序已在窗口创建前声明 per-monitor 感知（enable_dpi_awareness），
                    # selfcheck 的进程级探测在 Tk 初始化后取不到该状态，属误报
                    log("DPI 感知：per-monitor（已由界面声明）", "INFO", src="系统")
                    continue
                if r.name == "功能兼容性":
                    continue            # 与下方 compat 汇总行重复
                log(f"{r.name}：{r.message}", lv, src=r.category)

            from core import compat
            try:
                feats = compat.check_all_features(only_downgrade=True)
                bad = [f for f, ok, _r in feats if not ok]
                if bad:
                    log(f"功能兼容性：{len(bad)} 项在当前系统降级"
                        f"（{'、'.join(bad[:4])}{'…' if len(bad) > 4 else ''}）",
                        "WARN", src="系统")
                else:
                    log("功能兼容性：所有功能均适配当前系统", "OK", src="系统")
            except Exception:
                pass

            # 功能自检：逐个探测各功能模块核心只读接口（不碰 Tk）
            try:
                fres = selfcheck.run_function_checks()
            except Exception as e:
                log(f"功能自检失败: {e}", "WARN")
                fres = []
            fok = sum(1 for r in fres if r.severity == "ok")
            fwarn = sum(1 for r in fres if r.severity == "warn")
            ferr = sum(1 for r in fres if r.severity == "error")
            log(f"功能自检完成：{fok} 项正常 / {fwarn} 项警告 / {ferr} 项不可用",
                "WARN" if (fwarn or ferr) else "OK")
            for r in fres:
                if r.silent:
                    continue
                lv = {"ok": "INFO", "warn": "WARN", "error": "ERROR"}.get(
                    r.severity, "INFO")
                log(f"{r.name}：{r.message}", lv, src="功能")
            log("系统初始化完成", "OK")
            app._boot_heavy_done = True     # 仅置标志；启动画面由主线程轮询消费

        threading.Thread(target=run_heavy, daemon=True).start()

    app = shell_mod.App(pages=PAGES, log_lines=log_lines)
    app.is_admin = is_admin()
    app.snap = {}
    keyboard.bind_keys(app.root, app)      # 键盘测试页的全局按键监听
    app.log = log                    # 供各功能页写入执行日志
    app.need_redraw = False          # 页面可置 True 请求重绘（后台任务完成后）
    app._boot_gui_done = False       # 启动自检：轻量 GUI 检查是否完成
    app._boot_heavy_done = False     # 启动自检：后台重检查是否完成

    # 启动画面：主窗口已在 shell 里停在屏幕外（映射状态、布局正常），
    # 全部加载完成后由 finish_enter -> app.show() 移回屏幕中央
    from ui import splash as splash_mod
    sp = splash_mod.Splash(app.root)
    sp.set(0.12, "正在构建主界面…")

    app.start_prewarm()              # 启动后台逐页预渲染（切换秒开）
    app.root.after(1800, run_boot_checks)   # 自检序列：轻量 GUI 检查走主线程，其余后台执行
    hub = DataHub(log)
    app.hub = hub

    osinfo_ready = []                # 线程间传「已就绪」标志（Tk 只能主线程操作）

    def load_osinfo():
        """系统版本信息单独后台加载：首次调用需运行 PowerShell，不宜阻塞界面

        注意：Tkinter 只能在主线程操作，故此处只置标志位，
        由主线程的 refresh 循环负责触发侧栏重绘。
        """
        try:
            from core import sysinfo as si
            app.os_info = si.get_os_info()
            info = app.os_info or {}
            log(f"系统环境：{info.get('caption', '未知')} (Build {info.get('build', '—')})",
                "OK")
            osinfo_ready.append(True)
        except Exception as e:
            log(f"系统版本信息获取失败: {e}", "WARN")

    dash_tick = [0]                  # 指标卡更新计数（与 2 秒快组同步即可）
    last_dash_sig = [""]             # 上次磁盘/运行状态摘要（变化才整页重绘）

    def refresh():
        """高频：仅更新指标卡（各卡自带 tag 局部重绘，避免整页刷新闪烁）"""
        if not getattr(app, "alive", True):      # 窗口已关闭，停止定时任务
            return
        if osinfo_ready:             # 系统信息到位后补一次侧栏重绘
            osinfo_ready.clear()
            app.draw_sidebar()
        # 日志条数变化 → 刷新常驻日志底栏（只重绘小面板，不整页）
        if app._log_count_drawn != len(log_lines):
            app.draw_logbar()
        # 后台线程置入的弹层（详情弹层等）→ 主线程消费
        if getattr(app, "_pending_dialog", None):
            app._consume_pending_dialog()
        # 页面可设置 need_redraw 请求重绘（用于后台任务完成后刷新界面；
        # Tk 只能在主线程操作，故后台线程只置标志，由这里统一处理）
        if getattr(app, "need_redraw", False):
            app.need_redraw = False
            app.redraw_page()
        app.snap = hub.get()
        if app.current == "dash":
            dash_tick[0] += 1
            if dash_tick[0] % 2 == 0:        # 快组 2 秒一采，每秒重绘是浪费
                try:
                    dashboard.update(app.content_surf, app.snap)
                except Exception as e:
                    log(f"界面刷新异常: {type(e).__name__}: {e}", "WARN")
        app.root.after(1000, refresh)

    def refresh_slow():
        """低频：仅在仪表盘的磁盘/运行状态数据**实际变化**时才整页重绘。

        磁盘使用率、开机时长等是分钟级变化量，固定周期整页重绘
        （每次 400ms）曾造成持续 ~10% 的空闲 CPU。
        """
        if not getattr(app, "alive", True):      # 窗口已关闭，停止定时任务
            return
        if app.current == "dash":
            snap = app.snap or {}
            disk = tuple((d.get("letter"), d.get("pct")) for d in snap.get("disk") or [])
            stat = tuple(sorted((snap.get("stat") or {}).items()))
            sig = repr((disk, stat))
            if sig != last_dash_sig[0]:
                last_dash_sig[0] = sig
                app.redraw_page()
        app.root.after(4000, refresh_slow)

    hub.start()
    threading.Thread(target=load_osinfo, daemon=True).start()
    app.root.after(300, refresh)
    app.root.after(1200, refresh_slow)

    # ---------- 启动画面实时进度看门狗 ----------
    # 每个真实事件（预渲染页数 / GUI 自检 / 后台自检 / 首批系统数据）
    # 推进进度条；全部就绪后关闭启动画面、显示主窗口。
    # 兜底超时 20 秒：极端条件下任何单点失败都不应把用户挡在门外。
    _boot_ticks = [0]

    def finish_enter():
        if not getattr(app, "alive", True):
            return
        sp.close()
        app.show()                      # 主窗口从屏幕外移回中央并置前
        log("界面就绪", "OK")

    def boot_watcher():
        if not getattr(app, "alive", True) or sp.closed:
            return
        pre_n = getattr(app, "_prewarmed_n", 0)
        pre_t = getattr(app, "_prewarm_total", 1)
        pre_ok = getattr(app, "_prewarm_done", True)
        gui_ok = app._boot_gui_done
        heavy_ok = app._boot_heavy_done
        try:
            hub_ready = bool(hub.get().get("ready"))
        except Exception:
            hub_ready = False

        frac = 0.15 + 0.40 * min(1.0, pre_n / max(1, pre_t))
        if not pre_ok:
            stage = f"预渲染功能页面：{pre_n}/{pre_t}"
        elif not gui_ok:
            stage = "启动自检：界面组件检查…"
        elif not heavy_ok:
            stage = "启动自检：环境与功能探测…"
        elif not hub_ready:
            stage = "采集系统初始数据…"
        else:
            stage = "初始化完成，正在进入…"
        if gui_ok:
            frac = max(frac, 0.62)
        if heavy_ok:
            frac = max(frac, 0.84)
        if hub_ready:
            frac = max(frac, 0.94)

        _boot_ticks[0] += 1
        if (pre_ok and gui_ok and heavy_ok and hub_ready) or _boot_ticks[0] >= 60:
            sp.set(1.0, "初始化完成，正在进入…")
            app.root.after(500, finish_enter)
            return
        sp.set(frac, stage)
        app.root.after(350, boot_watcher)

    app.root.after(350, boot_watcher)

    if "--floatwin" in sys.argv:       # 验收用：启动即显示悬浮监控窗
        try:
            from ui import floatwin
            floatwin.start(app, on_close=lambda: None)
            log("桌面悬浮监控窗：已开启（--floatwin）", "OK", src="设置")
        except Exception as e:
            log(f"悬浮监控窗启动失败: {e}", "WARN", src="设置")
    return app


# 定时自动清理（main.py --auto-clean）执行的清理项：仅保留不会重启
# 系统服务 / 资源管理器的安全项，避免静默运行时打断用户正常操作。
_AUTO_CLEAN_KEYS = [
    "user_temp", "sys_temp", "recyclebin", "dns", "logs", "browser",
    "prefetch", "memdump", "wer", "delivery_opt", "upgrade_temp",
    "crash_dumps", "recent", "jump_lists", "inet_cache", "explorer_hist",
    "adobe_cache",
]


def run_auto_clean():
    """无界面自动清理（供 Windows 计划任务调用），结果写入 logs 目录。

    不创建 Tk 窗口，纯命令行运行。
    """
    from core import cleaner, utils
    lines = [f"UKK 优化 · 定时自动清理  {time.strftime('%Y-%m-%d %H:%M:%S')}",
             "=" * 60]
    try:
        keys = [k for k in _AUTO_CLEAN_KEYS if k in cleaner.CLEAN_ITEMS]
        total, reports = cleaner.clean_selected(keys)
        lines.append(f"共清理 {len(keys)} 项，释放 {utils.fmt_size(total)}")
        lines.extend(reports)
    except Exception as e:
        lines.append(f"清理失败：{type(e).__name__}: {e}")
    try:
        os.makedirs(os.path.join(_HERE, "logs"), exist_ok=True)
        path = os.path.join(_HERE, "logs",
                            f"自动清理-{time.strftime('%Y%m%d-%H%M%S')}.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass


_MUTEX_NAME = "UKK-Optimizer-{D47E8A31-6C2B-49F5-9E04-7B3A1C5D8F62}_SingleInstance"
_mutex_handle = None


def ensure_single_instance():
    """单实例锁：本程序同一时间只允许运行一个进程。

    用命名互斥量判定；已有实例时把现有窗口带回前台并提示退出。
    多开会导致双份定时刷新/扫描互相干扰，且两边同时整页渲染成倍卡顿。
    """
    global _mutex_handle
    k32 = ctypes.windll.kernel32
    try:
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool,
                                     ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
    except Exception:
        pass
    ERROR_ALREADY_EXISTS = 183
    handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
    if not handle:
        return True                     # 极端失败时放行，避免程序完全无法启动
    if k32.GetLastError() == ERROR_ALREADY_EXISTS:
        try:                            # 已有实例：把现有窗口恢复到前台
            u32 = ctypes.windll.user32
            hwnd = u32.FindWindowW(None, "UKK 优化")
            if hwnd:
                u32.ShowWindow(hwnd, 9)            # SW_RESTORE
                u32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        try:
            ctypes.windll.user32.MessageBoxW(
                None, "UKK 优化已经在运行，请勿重复启动。",
                "UKK 优化", 0x40)
        except Exception:
            pass
        return False
    _mutex_handle = handle              # 进程存活期间持有锁，进程退出自动释放
    return True


def main():
    if "--auto-clean" in sys.argv:
        run_auto_clean()
        return
    if not ensure_single_instance():
        sys.exit(0)
    enable_dpi_awareness()
    if False and not is_admin():          # 提权开关（调试期关闭，避免 UAC 弹窗）
        from ui import shell
        shell.relaunch_as_admin()
    try:
        build_app().run()
    except Exception:
        err = traceback.format_exc()
        try:
            os.makedirs(os.path.join(_HERE, "logs"), exist_ok=True)
            with open(os.path.join(_HERE, "logs", "crash.log"), "a",
                      encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + err + "\n")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
