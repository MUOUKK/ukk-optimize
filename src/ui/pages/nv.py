# -*- coding: utf-8 -*-
"""页面：NVIDIA 优化

对应效果图 #nv 区块：g4 监控卡（GPU/利用率/显存/功耗）+ 快捷操作 + 深度 3D 设置。
操作映射 core.nvidia；监控数据由 nvidia-smi 后台采集（5 秒周期）。

说明：效果图中「电源管理 / D3 省电」带开关；core 未提供状态查询函数，
按项目约定（开关必须反映真实状态）不绘制开关，保留按钮与风险标签。
"""
import threading

from ui import components as C
from ui.draw import round_rect
from ui import theme as T

S = T.S
PAD = T.PAD_PAGE

_state = {"m": None, "checked": False, "busy": "", "tick_on": False, "sel": {}}


def _sel_actions(key, labels):
    """成对按钮当前项着色：当前项 select（青底亮字），其余 ghost（同性能页）"""
    sel = _state["sel"]
    if key not in sel and labels:
        sel[key] = labels[0]
    cur = sel.get(key)
    return [(lb, "select" if lb == cur else "ghost") for lb in labels]


def _probe(app):
    """启动一次 GPU 指标采集，并在主线程注册 5s 周期重探测。

    线程规则：重试定时器必须在主线程注册——root.after 的跨线程调用
    会破坏 Tk/Tcl 线程状态（实测为连按键盘时 PyEval_RestoreThread
    崩溃的直接触发点）；work 线程只写数据 + 置重绘标志。"""
    def work():
        from core import nvidia as V
        try:
            _state["m"] = V.gpu_metrics()
        except Exception:
            _state["m"] = None
        app.request_redraw()          # 后台线程：仅置标志，主线程轮询消费

    threading.Thread(target=work, daemon=True).start()

    if threading.current_thread() is not threading.main_thread():
        # 后台整页渲染线程：root.after 只允许主线程注册；
        # 进入本页时 on_show 会在主线程补注册 5s 重探测链
        return

    if _state["tick_on"]:
        return
    _state["tick_on"] = True

    def tick():
        _state["tick_on"] = False
        if getattr(app, "alive", True) and app.current == "nv":
            _probe(app)               # after 回调在主线程执行，安全续链

    try:
        app.root.after(5000, tick)    # 仅主线程路径可达（on_show / 用户操作）
    except Exception:
        _state["tick_on"] = False


def _run(app, name, fn, risk=0):
    """执行 NVIDIA 操作；risk>=2 先弹二次确认"""
    def go():
        if _state["busy"]:
            app.log(f"NVIDIA：{_state['busy']} 正在执行，请稍候", "WARN")
            return
        _state["busy"] = name
        app.request_redraw()
        app.log(f"NVIDIA · {name}：开始执行", "INFO")

        def work():
            try:
                r = fn()
                ok, msg = (r if isinstance(r, tuple) and len(r) == 2
                           else (True, str(r)))
                app.log(f"NVIDIA · {name}：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"NVIDIA · {name}：执行异常 {e}", "ERROR")
            _state["busy"] = ""
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    if risk >= 2:
        app.dialog(
            f"确认执行 · {name}",
            [("该操作风险较高，可能影响系统、显示器或硬件，请确认后继续。", T.WARN)],
            [("取消", "secondary", None),
             ("确认执行", "danger", go)],
        )
    else:
        go()


def _invoke(app, opts, key, label):
    """从 opts 列表找到 (key,label) 对应的 (中文名, risk, fn) 并执行"""
    _state["sel"][key] = label
    for k, name, _desc, risk, acts in opts:
        if k == key:
            for lb, _kind, fn in acts:
                if lb == label:
                    _run(app, name, fn, risk)
                    return


def _open_nvidia_app(app):
    """打开 NVIDIA App（尝试常见安装路径）"""
    import os
    import subprocess
    candidates = [
        r"C:\Program Files\NVIDIA Corporation\NVIDIA app\CEF\NVIDIA app.exe",
        r"C:\Program Files\NVIDIA Corporation\NVIDIA App\CEF\NVIDIA App.exe",
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                subprocess.Popen([p])
                app.log("NVIDIA：已打开 NVIDIA App", "OK")
            except Exception as e:
                app.log(f"NVIDIA：打开 NVIDIA App 失败 {e}", "ERROR")
            return
    app.log("NVIDIA：未找到 NVIDIA App（可能未安装，可用 GeForce Experience 替代）",
            "WARN")


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于监控数据到位"""
    if _state["m"] is None and not _state["busy"]:
        _probe(app)                      # 预渲染时 draw 未跑，补启动采集
    elif _state["m"] is not None:
        app.request_redraw(0)            # 数据已就绪：用真实值重绘一次


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if _state["m"] is None and not _state["busy"]:
        _probe(app)
    m = _state["m"]

    # ---------------- g4 监控卡 ----------------
    name_full = (m or {}).get("name", "未检测到 NVIDIA 显卡")
    # 效果图形态："NVIDIA GeForce RTX 5070 Ti Laptop GPU" → "RTX 5070 Ti"
    import re
    mm = re.search(r"(RTX|GTX)\s*\d+\s*(Ti|SUPER)?", name_full)
    name_short = mm.group(0).strip() if mm else name_full
    driver = (m or {}).get("driver", "—")
    util = str((m or {}).get("utilization", "—"))
    clock_gpu = (m or {}).get("clock_gpu", "—")
    clock_mem = (m or {}).get("clock_mem", "—")
    try:
        mem_used_gb = float((m or {}).get("mem_used", 0)) / 1024.0
        mem_total_gb = float((m or {}).get("mem_total", 0)) / 1024.0
        mem_val = f"{mem_used_gb:.1f}"
        mem_unit = f"/ {mem_total_gb:.1f} GB"
    except (TypeError, ValueError):
        mem_val, mem_unit = "—", ""
    power = (m or {}).get("power_draw", "—")
    temp = (m or {}).get("temperature", "—")
    fan = (m or {}).get("fan_speed", "—")

    cards = [
        ("GPU", name_short, None, f"Laptop GPU · 驱动 {driver}", T.OK),
        ("实时利用率", util, "%", f"核心 {clock_gpu} MHz · 显存 {clock_mem} MHz",
         T.ACCENT),
        ("显存", mem_val, mem_unit, f"已用 {(m or {}).get('mem_used', '—')} MiB",
         T.TEXT),
        ("功耗", str(power), "W", f"温度 {temp}°C · 风扇 {fan} RPM", T.WARN),
    ]
    card_w = (cw - T.GAP * 3) / 4
    card_h = S(118)
    for i, (lb, val, unit, cap, color) in enumerate(cards):
        cx = x + i * (card_w + T.GAP)
        C.Metric(surf, cx, y, card_w, card_h, lb, str(val), unit or "",
                 cap, color=color)
    y += card_h + S(18)

    # ---------------- 快捷操作 ----------------
    from core import nvidia as V
    C.section_title(surf, x, y, "快捷操作", right=None, right_x=x + cw)
    y += S(32)
    btns = [
        ("打开 NVIDIA 控制面板",
         lambda: _run(app, "控制面板", V.open_control_panel)),
        ("打开 NVIDIA App", lambda: _run(app, "NVIDIA App", V.open_nvidia_app)),
        ("打开 GeForce Experience",
         lambda: _run(app, "GeForce Experience", V.open_geforce_experience)),
    ]
    bw = (cw - T.GAP * 2) / 3
    for i, (label, cb) in enumerate(btns):
        C.Btn(surf, x + i * (bw + T.GAP), y, bw, S(36), label,
              kind="secondary", font=(F.ui_family, -T._s(12), "normal"),
              on_click=cb)
    y += S(36) + S(18)

    # ---------------- 深度 3D 设置 ----------------
    inspector = "已就绪" if V.inspector_available() else "需 nvidiaProfileInspector.exe"
    C.section_title(surf, x, y, "深度 3D 设置", right=inspector, right_x=x + cw)
    y += S(32)
    opts = [
        ("power_mizer", "电源管理", "最高性能优先（PowerMizer）。GPU 功耗与温度升高，笔记本续航下降。",
         1, [("最高性能优先", "secondary", V.set_max_performance),
             ("自适应省电", "ghost", V.set_adaptive_power)]),
        ("shader_cache", "着色器缓存", "设为无限制，减少游戏内着色器编译卡顿。占用更多磁盘空间。",
         0, [("无限制", "secondary", V.set_shader_cache_unlimited)]),
        ("d3", "D3 省电", "禁用 GPU D3 省电状态，减少唤醒延迟。待机功耗上升（需重启生效）。",
         1, [("禁用（减少延迟）", "secondary", V.disable_nv_d3),
             ("恢复 D3 省电", "ghost", V.enable_nv_d3)]),
        ("color", "输出色彩范围", "完全 RGB（0-255）。显示器不支持全范围时灰阶可能发灰或异常。",
         2, [("完全 RGB", "secondary", V.set_display_color_full),
             ("有限 RGB", "ghost", V.set_display_color_limited)]),
        ("power_limit", "功耗上限", "设为最大值，解锁功耗墙。长期高负载可能影响硬件寿命，笔记本慎用。",
         3, [("拉满", "secondary", V.set_power_limit)]),
        ("lock_clocks", "核心频率锁定", "锁定到最大值，减少频率波动。发热与功耗显著上升。",
         3, [("锁定 → 最大", "secondary", V.set_lock_clocks),
             ("解除锁定", "ghost", V.reset_lock_clocks)]),
    ]
    cols = 3
    opt_w = (cw - T.GAP * (cols - 1)) / cols
    opt_h = S(118)
    for i, (key, name, desc, risk, acts) in enumerate(opts):
        r, c = divmod(i, cols)
        cx = x + c * (opt_w + T.GAP)
        cy = y + r * (opt_h + T.GAP)
        C.opt_card(surf, cx, cy, opt_w, opt_h, name, desc, risk=risk,
                   actions=_sel_actions(key, [lb for lb, _k, _f in acts]),
                   key=key,
                   on_action=lambda k, lb: _invoke(app, opts, k, lb))
    rows_n = (len(opts) + cols - 1) // cols
    y += rows_n * opt_h + max(0, rows_n - 1) * T.GAP + S(16)

    # ---------------- 驱动与调度 ----------------
    C.section_title(surf, x, y, "驱动与调度", right=None, right_x=x + cw)
    y += S(32)
    opts2 = [
        ("hags", "硬件加速 GPU 调度", "HAGS 可降低渲染延迟（2004+ 系统支持），开关均需重启生效。",
         1, [("启用 HAGS", "secondary", V.set_gpu_scheduling),
             ("关闭 HAGS", "ghost", V.disable_gpu_scheduling)]),
        ("drv_updates", "驱动自动更新", "阻断 Windows Update 自动替换 N 驱动，避免游戏驱动被降级。",
         1, [("阻断更新", "secondary", V.disable_driver_updates),
             ("恢复更新", "ghost", V.enable_driver_updates)]),
        ("compute_mode", "计算模式", "独占进程模式减少上下文切换开销，适合纯游戏场景。桌面/多应用请保持默认。",
         2, [("独占进程", "secondary", V.set_compute_mode_exclusive),
             ("恢复默认", "ghost", V.set_compute_mode_default)]),
        ("hdmi_audio", "HDMI 音频", "显示器/电视带音箱时可关闭 N 卡 HDMI 音频输出，省一份音频设备占用。",
         1, [("禁用 HDMI 音频", "secondary", V.disable_hdmi_audio),
             ("恢复 HDMI 音频", "ghost", V.enable_hdmi_audio)]),
        ("reset_gpu", "重置 GPU", "nvidia-smi 复位显卡，仅当驱动假死/黑屏时使用。需 GPU 空闲，正在运行的程序会中断。",
         3, [("重置 GPU", "secondary", V.reset_gpu)]),
    ]
    for i, (key, name, desc, risk, acts) in enumerate(opts2):
        r, c = divmod(i, cols)
        cx = x + c * (opt_w + T.GAP)
        cy = y + r * (opt_h + T.GAP)
        C.opt_card(surf, cx, cy, opt_w, opt_h, name, desc, risk=risk,
                   actions=_sel_actions(key, [lb for lb, _k, _f in acts]),
                   key=key,
                   on_action=lambda k, lb: _invoke(app, opts2, k, lb))
    rows_n = (len(opts2) + cols - 1) // cols
    y += rows_n * opt_h + max(0, rows_n - 1) * T.GAP + S(16)

    # ---------------- NVIDIA 组件与服务 ----------------
    C.section_title(surf, x, y, "组件与服务", right=None, right_x=x + cw)
    y += S(32)
    opts3 = [
        ("nv_telemetry", "NVIDIA 遥测", "停用 N 卡遥测服务与计划任务（TelemetryAggregator 等）。",
         1, [("禁用遥测", "secondary", V.disable_nv_telemetry)]),
        ("nv_container", "NVIDIA 容器服务", "停用 NVDisplay.Container 后台服务。控制面板/驱动安装时需临时恢复。",
         2, [("停用服务", "secondary", V.disable_nv_container),
             ("恢复服务", "ghost", V.restore_nv_services)]),
        ("nv_overlay", "GeForce 覆盖层", "关闭游戏内覆盖层（Alt+Z 面板）。不再响应游戏内快捷键，统计/录像功能停用。",
         1, [("禁用覆盖层", "secondary", V.disable_nv_overlay)]),
        ("nv_backend", "NVIDIA 后端任务", "停用 NvBackend 后台常驻任务（GameStream 预备进程）。",
         2, [("停用任务", "secondary", V.disable_nv_backend),
             ("恢复服务", "ghost", V.restore_nv_services)]),
        ("gfe", "GeForce Experience", "停用 GFE 自动优化与登录要求。仅保留驱动安装功能。",
         1, [("停用 GFE", "secondary", V.disable_geforce_experience),
             ("恢复服务", "ghost", V.restore_nv_services)]),
    ]
    for i, (key, name, desc, risk, acts) in enumerate(opts3):
        r, c = divmod(i, cols)
        cx = x + c * (opt_w + T.GAP)
        cy = y + r * (opt_h + T.GAP)
        C.opt_card(surf, cx, cy, opt_w, opt_h, name, desc, risk=risk,
                   actions=_sel_actions(key, [lb for lb, _k, _f in acts]),
                   key=key,
                   on_action=lambda k, lb: _invoke(app, opts3, k, lb))
    rows_n = (len(opts3) + cols - 1) // cols
    y += rows_n * opt_h + max(0, rows_n - 1) * T.GAP + S(16)

    cv.create_text(x, y + S(6),
                   text="高风险项（功耗上调 / 频率锁定 / 计算模式 / GPU 重置）执行前会二次确认。"
                        "所有改动均写入注册表并自动备份，可在「备份与恢复」中还原。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y
