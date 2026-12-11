# -*- coding: utf-8 -*-
"""页面：一键优化

页面结构：
  顶部三张预设方案卡（性能 / 均衡 / 高画质）
  → 优化清单（g2 网格 ×10，ck 复选框 + 风险标签，可自定义后手动执行）
  → 执行结果表（优化项 / 结果胶囊 / 说明）
预设方案与手动清单共用 core.performance / core.nvidia 的执行函数。
"""
import threading
import time

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

# (key, 名称, 风险, 描述) —— 名称/描述/风险与效果图逐字一致
ITEMS = [
    ("visual", "视觉效果 → 最佳性能", 2,
     "关闭窗口动画、透明与阴影。会强制结束并重启 explorer.exe，当前打开的资源管理器窗口将关闭。"),
    ("power", "电源计划 → 高性能", 1,
     "CPU 不再降频。笔记本功耗与发热上升、续航下降；缺少该计划 GUID 时命令会静默失败。"),
    ("core_park", "禁用 CPU 核心停泊", 0,
     "减少核心唤醒延迟。空载功耗与温度略升，仅影响当前电源方案。"),
    ("responsiveness", "系统响应 → 前台优先", 1,
     "写入 Win32PrioritySeparation=0x26。后台服务与传输类任务响应可能变慢，影响轻微。"),
    ("ntfs_time", "NTFS 最后访问时间戳 → 禁用", 1,
     "依赖访问时间的备份、审计、索引软件数据会失真。Win10/11 默认已禁用，多数情况无实际效果。"),
    ("ntfs83", "NTFS 8.3 短文件名 → 禁用", 2,
     "依赖短文件名的老安装程序或 16 位旧软件可能安装失败。已创建文件不受影响。"),
    ("telemetry", "禁用 Windows 遥测", 1,
     "停用 DiagTrack 等服务与计划任务。恢复不完整：部分值会写成非原值。"),
    ("throttling", "关闭网络节流", 1,
     "多媒体调度保留关到 0。后台音视频在重负载下可能卡顿。"),
    ("ads", "关闭推送广告与建议内容", 0,
     "仅关闭系统层面的推荐与锁屏提示，不影响应用自身通知。"),
    ("memory", "内存释放", 2,
     "强制所有进程工作集缩到最小。执行后短时间内磁盘 I/O 激增、系统整体变卡。"),
]

DEFAULT_CHECKED = {"visual", "power", "core_park", "responsiveness",
                   "ntfs_time", "telemetry", "throttling", "ads"}

_state = {"checked": set(DEFAULT_CHECKED), "busy": "",
          "results": None, "last": ""}


def _toggle(key, on):
    if on:
        _state["checked"].add(key)
    else:
        _state["checked"].discard(key)


SKIP_WORDS = ("不支持", "未启用", "默认已", "无需", "未找到")

PRESETS = [
    ("perf", "性能", "竞技帧率优先",
     "电源拉满、核心不休眠、前台优先，关闭视觉特效；NVIDIA 全力输出，适合游戏与高帧率场景。"),
    ("bal", "均衡", "日常办公兼顾",
     "平衡功耗与响应，关闭遥测、网络节流与系统推送，清理待机内存；NVIDIA 用自适应功耗。"),
    ("quality", "高画质", "3A 画质优先",
     "高性能电源并保留视觉特效，开启 GPU 调度与游戏模式；NVIDIA 完全色彩输出、功率上限拉满。"),
]


def _preset_steps(pkey):
    """返回预设方案步骤表 [(显示名, 无参fn, 风险)]（惰性导入 core）"""
    from core import performance as P
    from core import compat
    from core import nvidia as V

    def guard(key, fn):
        def step():
            return fn() if compat.is_feature_supported(key) \
                else (False, compat.get_unsupported_reason(key))
        return step

    def power_ultimate():
        r = P.set_power_plan("ultimate")
        return r if r[0] else P.set_power_plan("high")

    if pkey == "perf":
        return [
            ("电源计划 → 卓越性能（失败回退高性能）", power_ultimate, 1),
            ("禁用 CPU 核心停泊",
             guard("core_parking", lambda: P.set_core_parking(True)), 0),
            ("系统响应 → 前台优先", lambda: P.set_system_responsiveness(True), 1),
            ("视觉效果 → 最佳性能", lambda: P.set_visual_effects(True), 2),
            ("游戏模式 → 开启", lambda: P.set_game_mode(True), 0),
            ("Game DVR → 禁用", lambda: P.set_game_dvr(True), 0),
            ("GPU 硬件加速调度 → 开启", lambda: P.set_gpu_scheduling(True), 1),
            ("内存释放 + 清理待机列表", P.clear_standby_list, 2),
            ("禁用 Windows 遥测",
             guard("telemetry_enhanced", lambda: P.set_telemetry(True)), 1),
            ("关闭网络节流",
             guard("network_throttling", lambda: P.set_network_throttling(True)), 1),
            ("NVIDIA → 最高性能优先", V.set_max_performance, 1),
            ("NVIDIA → 着色器缓存无限制", V.set_shader_cache_unlimited, 0),
            ("NVIDIA → 关闭 D3 省电状态", V.disable_nv_d3, 0),
        ]
    if pkey == "bal":
        return [
            ("电源计划 → 平衡", lambda: P.set_power_plan("balance"), 1),
            ("CPU 核心停泊 → 恢复默认",
             guard("core_parking", lambda: P.set_core_parking(False)), 0),
            ("系统响应 → 恢复默认", lambda: P.set_system_responsiveness(False), 0),
            ("视觉效果 → 恢复默认", lambda: P.set_visual_effects(False), 1),
            ("禁用 Windows 遥测",
             guard("telemetry_enhanced", lambda: P.set_telemetry(True)), 1),
            ("关闭推送广告与建议内容", lambda: P.set_tips_notifications(True), 0),
            ("关闭网络节流",
             guard("network_throttling", lambda: P.set_network_throttling(True)), 1),
            ("清理待机内存", P.clear_standby_list, 2),
            ("NVIDIA → 自适应电源", V.set_adaptive_power, 1),
        ]
    return [
        ("电源计划 → 高性能", lambda: P.set_power_plan("high"), 1),
        ("禁用 CPU 核心停泊",
         guard("core_parking", lambda: P.set_core_parking(True)), 0),
        ("视觉效果 → 恢复默认（保留动画与阴影）",
         lambda: P.set_visual_effects(False), 1),
        ("GPU 硬件加速调度 → 开启", lambda: P.set_gpu_scheduling(True), 1),
        ("游戏模式 → 开启", lambda: P.set_game_mode(True), 0),
        ("禁用 Windows 遥测",
         guard("telemetry_enhanced", lambda: P.set_telemetry(True)), 1),
        ("关闭网络节流",
         guard("network_throttling", lambda: P.set_network_throttling(True)), 1),
        ("NVIDIA → 显示器色彩 → 完全输出", V.set_display_color_full, 2),
        ("NVIDIA → 功率上限拉满", V.set_power_limit, 3),
        ("NVIDIA → 着色器缓存无限制", V.set_shader_cache_unlimited, 0),
        ("NVIDIA → 关闭 D3 省电状态", V.disable_nv_d3, 0),
    ]


def _execute(app, steps, prefix="", label="一键优化"):
    """后台执行步骤表 [(显示名, fn, 风险)]；含高风险步骤先二次确认"""
    if _state["busy"]:
        app.log("一键优化正在执行中，请稍候", "WARN")
        return
    if not steps:
        app.log("一键优化：未选择任何项", "WARN")
        return

    def go():
        _state["busy"] = "run"
        _state["results"] = []
        t0 = time.time()
        app.log(f"一键优化：开始执行 {label}（{len(steps)} 项）", "INFO")
        app.request_redraw()

        def work():
            out = []
            for name, fn, _risk in steps:
                shown = f"{prefix}{name}"
                try:
                    r = fn()
                    ok, msg = (r if isinstance(r, tuple) and len(r) == 2
                               else (True, str(r)))
                except Exception as e:
                    ok, msg = False, f"执行异常: {e}"
                if not ok and not msg:
                    ok, msg = False, "命令静默失败（可能是条件不满足）"
                skipped = (not ok) and any(w in str(msg) for w in SKIP_WORDS)
                out.append((shown, "已跳过" if skipped else ("成功" if ok else "失败"),
                            str(msg), 1 if skipped else (0 if ok else 2)))
                app.log(f"一键优化 · {shown}：{msg}", "OK" if ok else "WARN")
            _state["results"] = out
            _state["last"] = f"上次执行：{time.strftime('今日 %H:%M')} · 用时 {time.time() - t0:.1f} 秒"
            _state["busy"] = ""
            app.log(f"{label}执行完毕：成功 {sum(1 for o in out if o[3] == 0)} / "
                    f"{len(out)}（结果见本页表格）", "OK")
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    high = [n for n, _fn, r in steps if r >= 2]
    if high:
        lines = [(f"方案含 {len(high)} 项高风险步骤，执行后可能重启资源管理器、"
                  "引起短时系统卡顿或增加硬件功耗与发热：", T.WARN)]
        lines += [(f"· {'、'.join(high)}", T.TEXT2)]
        app.dialog(
            f"确认执行 · {label}",
            lines,
            [("取消", "secondary", None),
             ("确认优化", "danger", go)],
        )
    else:
        go()


def _run_preset(app, pkey):
    """执行预设方案（后台线程）"""
    name = next(n for k, n, _t, _d in PRESETS if k == pkey)
    _execute(app, _preset_steps(pkey), prefix=f"[{name}] ",
             label=f"{name}方案")


def _run(app):
    """执行手动勾选的优化项（后台线程）"""
    keys = [k for k, *_ in ITEMS if k in _state["checked"]]
    if not keys:
        app.log("一键优化：未勾选任何项", "WARN")
        return
    from core import performance as P
    from core import compat
    mapping = {
        "visual": lambda: P.set_visual_effects(True),
        "power": lambda: P.set_power_plan("high"),
        "core_park": lambda: (P.set_core_parking(True)
                              if compat.is_feature_supported("core_parking")
                              else (False, compat.get_unsupported_reason("core_parking"))),
        "responsiveness": lambda: P.set_system_responsiveness(True),
        "ntfs_time": lambda: (P.set_ntfs_last_access(True)
                              if compat.is_feature_supported("ntfs_last_access")
                              else (False, compat.get_unsupported_reason("ntfs_last_access"))),
        "ntfs83": lambda: P.set_ntfs_83name(True),
        "telemetry": lambda: (P.set_telemetry(True)
                              if compat.is_feature_supported("telemetry_enhanced")
                              else (False, "当前系统版本不支持增强遥测控制")),
        "throttling": lambda: (P.set_network_throttling(True)
                               if compat.is_feature_supported("network_throttling")
                               else (False, compat.get_unsupported_reason("network_throttling"))),
        "ads": lambda: P.set_tips_notifications(True),
        "memory": lambda: (True, P.release_memory()),
    }
    name_of = {k: n for k, n, *_ in ITEMS}
    risk_of = {k: r for k, _n, r, _d in ITEMS}
    _execute(app, [(name_of[k], mapping[k], risk_of[k]) for k in keys],
             label="手动所选项目")


def _preset_card(surf, x, y, w, h, name, tag, desc, on_run):
    """预设方案卡：名称 + 副标语 + 说明 + 底部「执行」按钮

    卡片本体不可点击 —— 预设含高风险步骤、有实际系统副作用，
    误点卡片正文即触发执行过于危险，入口只有「执行」按钮。
    """
    cv = surf.cv
    F = T.fonts()
    C.card(surf, x, y, w, h, outline=T.LINE2)
    px, py = x + S(14), y + S(12)
    cv.create_text(px, py + S(9), text=name, fill=T.TEXT,
                   font=F.card_title, anchor="w")
    cv.create_text(px, py + S(31), text=tag, fill=T.ACCENT,
                   font=(F.ui_family, -T._s(12), "bold"), anchor="w")
    C._wrap_text(cv, px, py + S(52), desc, F.caption, T.TEXT3,
                 w - S(28), S(17), max_lines=2)
    bw, bh = S(96), S(26)
    C.Btn(surf, x + (w - bw) / 2, y + h - S(12) - bh, bw, bh, "执行",
          kind="primary", small=True, on_click=on_run)


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    # ---------------- 选择优化方案 ----------------
    C.section_title(surf, x, y, "选择优化方案")
    y += S(30)
    card_w = (cw - T.GAP * 2) / 3
    card_h = S(148)
    for i, (pkey, name, tag, desc) in enumerate(PRESETS):
        cx = x + i * (card_w + T.GAP)
        _preset_card(surf, cx, y, card_w, card_h, name, tag, desc,
                     on_run=lambda k=pkey: _run_preset(app, k))
    y += card_h + S(6)
    cv.create_text(x, y + S(6),
                   text="⚠ 方案一键执行、不提供整体回退——各项需到对应功能页单独恢复；含高风险步骤时执行前会二次确认。",
                   fill=T.WARN, font=F.caption, anchor="w")
    y += S(30)

    # ---------------- 优化清单（高级自定义） ----------------
    sel_txt = f"已选 {len(_state['checked'])} / {len(ITEMS)} 项"
    b_h, bw = S(26), S(76)
    bx = x + cw - bw
    C.Btn(surf, bx, y - S(3), bw, b_h, "取消全选", kind="secondary",
          small=True, on_click=lambda: (_state["checked"].clear(),
                                        app.request_redraw()))
    C.Btn(surf, bx - S(8) - bw, y - S(3), bw, b_h, "一键全选",
          kind="secondary", small=True,
          on_click=lambda: (_state["checked"].update(k for k, *_ in ITEMS),
                            app.request_redraw()))
    bw_run = S(84)
    bx_run = bx - S(8) - bw - S(8) - bw_run
    C.Btn(surf, bx_run, y - S(3), bw_run, b_h, "执行所选", kind="primary",
          small=True, on_click=lambda: _run(app))
    tx = bx_run - S(10) - int(F.measure(sel_txt, F.caption))
    C.section_title(surf, x, y, "优化清单")
    cv.create_text(tx, y + S(10), text=sel_txt, fill=T.TEXT3,
                   font=F.caption, anchor="w")
    y += S(32)
    cols = 2
    card_w = (cw - T.GAP * (cols - 1)) / cols
    card_h = S(76)
    for i, (key, name, risk, desc) in enumerate(ITEMS):
        r, c = divmod(i, cols)
        cx = x + c * (card_w + T.GAP)
        cy = y + r * (card_h + T.GAP)
        C.opt_card(surf, cx, cy, card_w, card_h, name, desc, risk=risk,
                   key=key, check=key in _state["checked"], on_check=_toggle)
    rows = (len(ITEMS) + cols - 1) // cols
    y += rows * card_h + max(0, rows - 1) * T.GAP + S(18)

    # ---------------- 执行结果 ----------------
    C.section_title(surf, x, y, "执行结果",
                    right=_state["last"] or "尚未执行", right_x=x + cw)
    y += S(32)
    results = _state["results"] or []
    trows = [[o[0], ("pill", o[1], o[3]), o[2]] for o in results]
    th = C.data_table(
        surf, x, y, cw,
        [("优化项", T._s(172), "w"), ("结果", T._s(88), "w"),
         ("说明", cw - T._s(296), "w")],
        trows if trows else [["—", ("pill", "待执行", 3), "点击上方方案卡「执行」，或勾选清单后点击「执行所选」"]])
    y += th + S(14)

    cv.create_text(x, y + S(6),
                   text="结果分三态：成功 / 已跳过（条件不满足，非失败）/ 失败（附原因）。"
                        "全部操作已写入日志，可在「备份与恢复」中查看与还原。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y
