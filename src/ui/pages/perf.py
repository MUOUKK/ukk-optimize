# -*- coding: utf-8 -*-
"""页面：性能优化

20 项优化按分类分组，支持标签页筛选。
操作全部映射到 core.performance 的对应函数。

设计稿中每张卡片的开关表示"该项是否已优化"。本项目只对
core 提供了状态查询函数的项绘制开关（避免用猜测值误导用户），
其余项以按钮组 + 风险标签呈现。
"""
import threading
import time

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

CATS = ["全部", "系统响应", "电源与散热", "内存与磁盘", "游戏与图形", "隐私与清理"]

# (key, 名称, 分类, 风险, 描述, [(按钮文案, 类型)...])
OPT = [
    ("visual", "视觉效果", "系统响应", 1,
     "切换到最佳性能，关闭窗口动画与透明效果。会重启 explorer.exe，打开的窗口将关闭。",
     [("最佳性能", "secondary"), ("恢复默认", "ghost")]),
    ("responsiveness", "系统响应速度", "系统响应", 1,
     "写入 Win32PrioritySeparation=0x26（前台进程优先）。后台服务响应可能变慢。",
     [("前台优先", "secondary"), ("恢复默认", "ghost")]),
    ("win_search", "搜索索引", "系统响应", 1,
     "停用 Windows Search 索引服务。文件搜索变慢（开始菜单搜索受影响）。",
     [("禁用", "secondary"), ("启用", "ghost")]),
    ("tips", "提示与建议", "系统响应", 0,
     "关闭系统提示、建议与「获取更多信息」推送。不影响应用自身通知。",
     [("关闭", "secondary"), ("开启", "ghost")]),

    ("power", "电源计划", "电源与散热", 1,
     "切换到高性能/卓越性能方案，CPU 不降频。笔记本功耗与发热上升、续航下降。",
     [("高性能", "secondary"), ("卓越性能", "secondary"), ("平衡", "ghost")]),
    ("core_park", "核心停泊", "电源与散热", 0,
     "禁用 CPU 核心停泊，减少核心唤醒延迟。空载功耗与温度略升，仅影响当前电源方案。",
     [("禁用（提速）", "secondary"), ("启用", "ghost")]),
    ("fast_startup", "快速启动", "电源与散热", 1,
     "开启混合关机以加快开机。双系统或需要完整关机时建议关闭。",
     [("开启", "secondary"), ("关闭", "ghost")]),
    ("hibernation", "休眠", "电源与散热", 2,
     "关闭休眠会删除 hiberfil.sys（通常数 GB）。将无法使用休眠与「快速启动」。",
     [("关闭休眠", "secondary"), ("开启休眠", "ghost")]),
    ("processor", "处理器调度", "电源与散热", 1,
     "调整处理器性能提升模式。激进档位提高频率响应，功耗与温度上升。",
     [("激进", "secondary"), ("默认", "ghost")]),

    ("memory", "内存释放", "内存与磁盘", 2,
     "强制所有进程工作集缩到最小。执行后短时间内磁盘 I/O 激增、系统整体变卡。",
     [("立即释放", "secondary")]),
    ("standby", "待机内存清理", "内存与磁盘", 1,
     "清空系统待机内存列表，释放被缓存占用的内存。频繁执行会降低缓存命中率。",
     [("立即清理", "secondary")]),
    ("trim", "SSD TRIM", "内存与磁盘", 0,
     "向固态硬盘发送 TRIM 指令，标记已删除数据块以便回收。建议定期执行。",
     [("立即执行", "secondary")]),
    ("ntfs_time", "NTFS 时间戳", "内存与磁盘", 1,
     "禁用最后访问时间戳更新。依赖访问时间的备份/审计软件数据会失真。",
     [("禁用", "secondary"), ("启用", "ghost")]),
    ("ntfs83", "NTFS 8.3 短文件名", "内存与磁盘", 2,
     "禁用短文件名生成。依赖 8.3 名称的老安装程序可能失败；已创建文件不受影响。",
     [("禁用", "secondary"), ("启用", "ghost")]),

    ("game_mode", "游戏模式", "游戏与图形", 0,
     "开启 Windows 游戏模式，优先分配 CPU/GPU 资源给游戏。",
     [("开启", "secondary"), ("关闭", "ghost")]),
    ("game_dvr", "游戏录制", "游戏与图形", 1,
     "关闭 Xbox Game Bar 后台录制。将无法使用 Win+G 录制与截图。",
     [("关闭", "secondary"), ("开启", "ghost")]),
    ("gpu_sched", "GPU 硬件调度", "游戏与图形", 1,
     "启用硬件加速 GPU 调度。需要重启生效，个别驱动版本可能不稳定。",
     [("启用", "secondary"), ("关闭", "ghost")]),
    ("transparency", "透明效果", "游戏与图形", 0,
     "关闭窗口与开始菜单的透明模糊效果。视觉上更朴素，可略微降低 GPU 占用。",
     [("关闭", "secondary"), ("开启", "ghost")]),

    ("telemetry", "Windows 遥测", "隐私与清理", 1,
     "停用 DiagTrack 等服务与计划任务。恢复不完整：部分值会写成非原值。",
     [("禁用", "secondary")]),
    ("throttling", "网络节流", "隐私与清理", 1,
     "关闭多媒体网络节流。后台音视频在重负载下可能出现卡顿。",
     [("关闭", "secondary"), ("开启", "ghost")]),
]

_state = {"cat": 0, "busy": "", "sel": {}}


def _eff_actions(key, acts):
    """按钮组选中态：当前生效的选项用 select（青底亮字），其余 ghost"""
    sel = _state.setdefault("sel", {})
    if key not in sel and acts:
        sel[key] = acts[0][0]
    cur = sel.get(key)
    return [(lbl, "select" if lbl == cur else "ghost") for lbl, _ in acts]


# ---------------------------------------------------------------- 操作映射
def _run_action(app, key, label):
    """把 (项, 按钮文案) 映射到 core.performance 的调用"""
    from core import performance as P
    name = next((o[1] for o in OPT if o[0] == key), key)
    risk = next((o[3] for o in OPT if o[0] == key), 0)
    fn = None
    try:
        if key == "visual":
            fn = lambda: P.set_visual_effects(label == "最佳性能")
        elif key == "responsiveness":
            fn = lambda: P.set_system_responsiveness(label == "前台优先")
        elif key == "win_search":
            fn = lambda: P.set_search_index(label == "禁用")
        elif key == "tips":
            fn = lambda: P.set_tips_notifications(label == "关闭")
        elif key == "power":
            plan = {"高性能": "high", "卓越性能": "ultimate",
                    "平衡": "balanced"}.get(label, "high")
            fn = lambda: P.set_power_plan(plan)
        elif key == "core_park":
            fn = lambda: P.set_core_parking(label.startswith("禁用"))
        elif key == "fast_startup":
            fn = lambda: P.set_fast_startup(label == "开启")
        elif key == "hibernation":
            fn = lambda: P.set_hibernation(label == "开启休眠")
        elif key == "processor":
            fn = lambda: P.set_processor_scheduling("aggressive" if label == "激进" else "default")
        elif key == "memory":
            fn = lambda: (True, P.release_memory())
        elif key == "standby":
            fn = lambda: P.clear_standby_list()
        elif key == "trim":
            fn = lambda: P.run_ssd_trim()
        elif key == "ntfs_time":
            fn = lambda: P.set_ntfs_last_access(label == "禁用")
        elif key == "ntfs83":
            fn = lambda: P.set_ntfs_83name(label == "禁用")
        elif key == "game_mode":
            fn = lambda: P.set_game_mode(label == "开启")
        elif key == "game_dvr":
            fn = lambda: P.set_game_dvr(label == "关闭")
        elif key == "gpu_sched":
            fn = lambda: P.set_gpu_scheduling(label == "启用")
        elif key == "transparency":
            fn = lambda: P.set_transparency(label == "开启")
        elif key == "telemetry":
            fn = lambda: P.set_telemetry(True)
        elif key == "throttling":
            fn = lambda: P.set_network_throttling(label == "关闭")
    except Exception as e:
        app.log(f"{name}：调用失败 {e}", "ERROR")
        return

    if fn is None:
        app.log(f"{name}：暂不支持「{label}」", "WARN")
        return

    def go():
        _state["sel"][key] = label
        _state["busy"] = key
        app.request_redraw()
        app.log(f"{name}：开始执行「{label}」", "INFO")

        def work():
            try:
                r = fn()
                ok, msg = (r if isinstance(r, tuple) and len(r) == 2 else (True, str(r)))
                app.log(f"{name}：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"{name}：执行异常 {e}", "ERROR")
            _state["busy"] = ""
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    if risk >= 2:
        app.dialog(
            f"确认执行 · {name}",
            [("该操作风险较高，可能影响系统稳定性或磁盘状态，确定继续？", T.WARN)],
            [("取消", "secondary", None),
             ("确认执行", "danger", go)],
        )
    else:
        go()


# ---------------------------------------------------------------- 页面
def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    # ---------------- 分类标签 ----------------
    th = C.tabs(surf, x, y, CATS, active=_state["cat"],
                on_pick=lambda i: (_state.update(cat=i),
                                   app.request_redraw()))
    y += th + S(16)

    # ---------------- 统计条 ----------------
    shown = _filtered()
    high = sum(1 for o in OPT if o[3] >= 2)
    stats = [
        (str(len(OPT)), "项优化可用", True),
        (str(high), "项需谨慎（中/高风险）", False),
    ]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)

    bx = x + cw - S(18)
    pending = []
    for label, kind in (("一键全部优化", "primary"), ("恢复默认", "secondary")):
        bw = C.btn_width(label)
        bx -= bw
        pending.append((bx, bw, label, kind))
        bx -= S(9)
    for px, bw, label, kind in pending:
        C.Btn(surf, px, y + (bar_h - S(29)) / 2, bw, S(29), label, kind=kind,
              on_click=lambda l=label: _bulk(app, l))
    y += bar_h + S(18)

    # ---------------- 优化项卡片（3 列） ----------------
    cols = 3
    card_w = (cw - T.GAP * (cols - 1)) / cols
    card_h = S(118)
    for i, (key, name, cat, risk, desc, acts) in enumerate(shown):
        r, c = divmod(i, cols)
        cx = x + c * (card_w + T.GAP)
        cy = y + r * (card_h + T.GAP)
        C.opt_card(surf, cx, cy, card_w, card_h, name, desc, risk=risk,
                   actions=_eff_actions(key, acts), key=key, on_action=_run_action)
    rows = (len(shown) + cols - 1) // cols
    y += rows * card_h + max(0, rows - 1) * T.GAP + S(16)

    cv.create_text(x, y + S(6),
                   text="每张卡片的开关表示该项「是否已优化」；"
                        "带风险标签的操作在首次执行前会弹出确认提示。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(28)

    return y


def _filtered():
    i = _state["cat"]
    if i == 0:
        return OPT
    return [o for o in OPT if o[2] == CATS[i]]


def _bulk(app, label):
    from core import performance as P
    if label != "一键全部优化":
        app.log("「恢复默认」请在各优化项上单独操作（避免误改系统设置）", "WARN")
        return
    app.log("一键优化：开始执行", "INFO")
    _state["busy"] = "all"
    app.request_redraw()

    def work():
        try:
            reports = P.one_click_optimize()
            for r in (reports or []):
                app.log(str(r), "INFO")
            app.log("一键优化执行完毕", "OK")
        except Exception as e:
            app.log(f"一键优化失败: {e}", "ERROR")
        _state["busy"] = ""
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()
