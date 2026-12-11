# -*- coding: utf-8 -*-
"""页面：系统信息

硬件、运行状态、磁盘、网络、电池、显示器全方位信息。
数据映射 core.sysinfo 的各 getter；后台线程逐组采集、增量刷新。
"""
import threading

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

_state = {"groups": {}, "started": False, "busy": True}


def _load_all(app):
    if _state["started"]:
        return
    _state["started"] = True

    def work():
        from core import sysinfo as SI

        def put(key, data):
            _state["groups"][key] = data
            app.request_redraw()

        try:
            put("os", SI.get_os_info())
        except Exception:
            put("os", {})
        try:
            put("cpu", SI.get_cpu_info())
        except Exception:
            put("cpu", {})
        try:
            put("board", SI.get_motherboard_info())
        except Exception:
            put("board", {})
        try:
            put("mem", SI.get_memory_info())
        except Exception:
            put("mem", {})
        try:
            put("gpu", SI.get_gpu_info())
        except Exception:
            put("gpu", [])
        try:
            put("disks", SI.get_disk_usage_list())
        except Exception:
            put("disks", [])
        try:
            put("phys", SI.get_storage_info())
        except Exception:
            put("phys", [])
        try:
            put("net", SI.get_network_info())
        except Exception:
            put("net", [])
        try:
            put("monitors", SI.get_display_info())
        except Exception:
            put("monitors", [])
        try:
            put("bat", SI.get_battery_info())
        except Exception:
            put("bat", {})
        try:
            put("sound", SI.get_sound_info())
        except Exception:
            put("sound", [])
        try:
            put("status", SI.get_runtime_status())
        except Exception:
            put("status", {})
        _state["busy"] = False
        app.log("系统信息采集完成", "OK")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于采集数据到位"""
    if _state["busy"]:
        return                              # 采集中，完成后会请求重绘当前页
    if _state["groups"]:
        app.request_redraw(0)               # 数据已就绪：用真实值重绘一次


def _fmt_gb(v):
    try:
        return f"{int(v) / (1 << 30):.1f} GB"
    except (TypeError, ValueError):
        return "—"


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    _load_all(app)
    g = _state["groups"]

    os_i = g.get("os") or {}
    cpu_i = g.get("cpu") or {}
    board_i = g.get("board") or {}
    mem_i = g.get("mem") or {}
    status = g.get("status") or {}

    # ---------------- 顶部概览卡 ----------------
    top_h = S(96)
    C.card(surf, x, y, cw, top_h)
    px, py = x + S(16), y + S(14)
    summary = [
        (os_i.get("caption", "—").replace("Microsoft ", ""), f"Build {os_i.get('build', '—')}"),
        (cpu_i.get("name", "—").split("@")[0].strip()[:28],
         f"{cpu_i.get('cores', '—')} 核 / {cpu_i.get('threads', '—')} 线程"),
        (_fmt_gb(mem_i.get("total")),
         f"{status.get('mem_used', '—')} 已用"),
        (board_i.get("board_model", "—"), board_i.get("board_mfr", "—")),
    ]
    qw = (cw - S(32) - S(28) * 3) / 4
    for i, (t1, t2) in enumerate(summary):
        qx = px + i * (qw + S(28))
        cv.create_text(qx, py + S(10), text=t1 or "—", fill=T.TEXT,
                       font=F.card_title, anchor="w")
        cv.create_text(qx, py + S(36), text=t2 or "", fill=T.TEXT3,
                       font=F.caption, anchor="w")
    y += top_h + S(18)

    # ---------------- 分组卡片（2 列） ----------------
    def rows_os():
        return [("版本", os_i.get("caption", "—")),
                ("架构", os_i.get("arch", "—")),
                ("Build", os_i.get("build", "—")),
                ("安装日期", os_i.get("install_date", "—")),
                ("上次启动", os_i.get("last_boot", "—")),
                ("当前用户", os_i.get("user", "—"))]

    def rows_cpu():
        virt = "支持" if str(cpu_i.get("virt", "")).lower() == "true" else "不支持"
        return [("处理器", cpu_i.get("name", "—")),
                ("核心/线程", f"{cpu_i.get('cores', '—')} 核 / {cpu_i.get('threads', '—')} 线程"),
                ("基准/当前频率", f"{cpu_i.get('max_freq', '—')} / {cpu_i.get('cur_freq', '—')} MHz"),
                ("L2 / L3 缓存", f"{cpu_i.get('l2_cache', '—')} / {cpu_i.get('l3_cache', '—')} KB"),
                ("虚拟化", virt),
                ("当前负载", f"{cpu_i.get('load', '—')} · 系统 {status.get('cpu', '—')}")]

    def rows_board():
        return [("主板", f"{board_i.get('board_mfr', '—')} {board_i.get('board_model', '')}"),
                ("版本", board_i.get("board_version", "—")),
                ("序列号", board_i.get("board_serial", "—")),
                ("BIOS", f"{board_i.get('bios_mfr', '—')} {board_i.get('bios_version', '')}"),
                ("BIOS 日期", board_i.get("bios_date", "—"))]

    def rows_mem():
        out = [("总容量", _fmt_gb(mem_i.get("total")))]
        for i, s in enumerate((mem_i.get("slots") or [])[:3]):
            cap = s.get("capacity", "—")
            out.append((f"插槽 {s.get('device', i + 1)}",
                        f"{_fmt_gb(cap)} · {s.get('speed', '—')} MHz · {s.get('manufacturer', '—')}"))
        return out[:5]

    def rows_gpu():
        out = []
        for i, gc in enumerate((g.get("gpu") or [])[:3]):
            if isinstance(gc, dict):
                out.append((f"显卡 {i + 1}", gc.get("name", "—")))
        return out or [("显卡", "—")]

    def rows_disk():
        out = []
        for i, pd in enumerate((g.get("phys") or [])[:2]):
            if isinstance(pd, dict):
                extra = f" · {pd.get('interface')}" if pd.get("interface") else ""
                out.append((f"硬盘 {i + 1}",
                            f"{pd.get('model', '—')} · {pd.get('size_gb', '—')}GB{extra}"))
        for d in (g.get("disks") or [])[:3]:
            out.append((f"{d.get('letter', '—')} 盘",
                        f"{d.get('used', '—')} / {d.get('total', '—')}（{d.get('pct', 0)}%）"))
        return out or [("磁盘", "—")]

    def rows_net():
        nets = g.get("net") or []
        out = []
        for i, n in enumerate(nets[:2]):
            out.append((f"网卡 {i + 1}",
                        f"{n.get('description', '—')} · {n.get('mac', '—')}"))
        if nets:
            out.append(("IP 地址", nets[0].get("ip", "—")))
            out.append(("网关", nets[0].get("gateway", "—")))
        return out or [("网络", "—")]

    def rows_mon():
        out = []
        for i, mn in enumerate((g.get("monitors") or [])[:3]):
            label = f"显示器 {i + 1}"
            # Screen API 返回 resolution/device/primary + EnumDisplaySettings 补充 phys_res/refresh/bits
            if mn.get("phys_res"):
                tag = " · 主屏" if str(mn.get("primary", "")).lower() == "true" else ""
                out.append((label,
                            f"{mn['phys_res']} @ {mn.get('refresh', '—')}Hz · {mn.get('bits', '—')}位{tag}"))
            elif mn.get("resolution"):
                tag = " · 主屏" if str(mn.get("primary", "")).lower() == "true" else ""
                out.append((label, f"{mn['resolution']}{tag}"))
            else:
                out.append((label,
                            f"{mn.get('name', '—')} · {mn.get('size', '—')}"))
        return out or [("显示器", "—")]

    def rows_sound():
        out = []
        for i, sd in enumerate((g.get("sound") or [])[:5]):
            out.append((f"声卡 {i + 1}", sd.get("name", "—")))
        return out or [("声卡", "—")]

    def rows_bat():
        bat = g.get("bat") or {}
        if not bat:
            return [("电池", "未检测到电池（台式机）")]
        return [("电量", bat.get("charge", "—")),
                ("状态", bat.get("status", "—")),
                ("预计续航", bat.get("runtime", "—"))]

    cards = [
        ("操作系统", rows_os), ("处理器", rows_cpu),
        ("主板与 BIOS", rows_board), ("内存", rows_mem),
        ("显卡", rows_gpu), ("磁盘", rows_disk),
        ("网络", rows_net), ("显示器", rows_mon),
        ("声卡", rows_sound), ("电池", rows_bat),
        ("运行状态", lambda: [(k, v) for k, v in (status or {}).items()
                              if k in ("cpu", "mem_load", "mem_used",
                                       "mem_total", "uptime")]),
    ]

    cols = 2
    card_w = (cw - T.GAP) / 2
    card_h = S(196)
    for i, (title, rows_fn) in enumerate(cards):
        r, c = divmod(i, cols)
        cx = x + c * (card_w + T.GAP)
        cy = y + r * (card_h + T.GAP)
        C.info_card(surf, cx, cy, card_w, card_h, title, rows_fn())
    rows_n = (len(cards) + cols - 1) // cols
    y += rows_n * card_h + max(0, rows_n - 1) * T.GAP + S(16)

    cv.create_text(x, y + S(6),
                   text="说明：全部信息来自本机实时采集（WMI / nvidia-smi / 系统接口），不含缓存。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y
