# -*- coding: utf-8 -*-
"""页面：系统实时数据（仪表盘）

样式对齐设计稿 ui-design/index.html：
  - 利用率卡（CPU/GPU）底部为折线（历史趋势），温度/内存/固态为百分比条形图
  - 温度类卡片带状态徽标（正常 / 偏热）
  - 内存占用数值用次级文本色（非强调色）
  - 磁盘分区带卷标与分区数标签，网络显示实时速率

数据来源为 `surf.app.snap`（由 main.DataHub 后台线程采集）。
刷新分两档：
  - update()  高频，只重画指标卡（各卡自带独立小图）
  - draw()    低频整页重绘，刷新磁盘、运行状态与日志
"""
from ui import components as C
from ui import theme as T
from ui.draw import progress, round_rect

PAD = T.PAD_PAGE
GAP = T.GAP
S = T.S

COLS = 3                       # 指标卡列数（6 张 → 3 列 × 2 行）


def _mem_caption(snap):
    """内存卡说明行：容量

    内存温度需第三方硬件监控工具（LibreHardwareMonitor 等）才能读取，
    数据源已让位给主板温度（ACPI 热区）；此处仅显示容量。
    """
    return snap.get("mem_cap") or "正在读取…"


def _cards(snap):
    """指标卡定义：(键, 标题, 值, 单位, 说明, 数值色, 折线序列, 状态胶囊, 折线色)

    配色取自设计稿：CPU 利用率强调色、CPU 温度警告色、GPU 温度成功色、
    内存占用为正文色（折线用次级文本色）。
    """
    return [
        ("cpu", "CPU 利用率", snap.get("cpu", "--"), "%",
         snap.get("cpu_cap") or "正在读取…",
         snap.get("cpu_color") or T.ACCENT, snap.get("cpu_hist"), None, None),
        ("ctemp", "CPU 温度", snap.get("ctemp", "--"), "°C",
         "正常范围 < 85°C", T.WARN, None, snap.get("ctemp_state"), None),   # 温度走百分比条形图
        ("gutil", "GPU 利用率", snap.get("gutil", "--"), "%",
         snap.get("gmem_cap") or "正在检测显卡…", T.OK,
         snap.get("gutil_hist"), None, None),
        ("gtemp", "GPU 温度", snap.get("gtemp", "--"), "°C",
         snap.get("gtemp_cap") or "正在检测显卡…", T.OK,
         None, snap.get("gtemp_state"), None),   # 温度走百分比条形图
        ("mem", "内存占用", snap.get("mem", "--"), "%",
         _mem_caption(snap), T.TEXT, None, None, T.TEXT2),                          # 内存卡走百分比条
        ("stemp", "固态温度", snap.get("stemp", "--"), "°C",
         snap.get("stemp_cap") or "正在读取硬盘…", T.INFO,
         None, snap.get("stemp_state"), None),   # 固态走百分比条形图
    ]


def update(surf, snap):
    """高频刷新：只更新指标卡"""
    m = getattr(surf, "metrics", None)
    if not m:
        return
    for key, label, value, unit, caption, color, values, state, line_color in _cards(snap):
        obj = m.get(key)
        if obj is not None:
            # 百分比类指标卡带横向进度条（规范：内存占用卡显示条形图；
            # 利用率卡走折线，比例条对折线卡不生效）
            ratio = None
            # 图形规范：CPU/GPU 利用率 = 折线；其余（温度/内存/固态）= 百分比条形图
            if key in ("mem", "ctemp", "gtemp", "stemp"):
                try:
                    ratio = max(0.0, min(1.0, float(snap.get(key, 0) or 0) / 100.0))
                except (TypeError, ValueError):
                    ratio = None
            obj.set(value, values=values, color=color, caption=caption,
                    ratio=ratio, state=state, line_color=line_color)


def _disk_color(pct):
    if pct >= 90:
        return T.DANGER
    if pct >= 75:
        return T.WARN
    return T.ACCENT


def _open_fullscreen(app):
    """打开全屏实时监控窗口"""
    from ui import fullscreen
    fullscreen.open_monitor(app)


def draw(surf, ox, oy, w, h):
    """绘制仪表盘，返回内容总高度"""
    snap = getattr(surf.app, "snap", None) or {}
    F = T.fonts()
    cv = surf.cv
    x = PAD
    y = S(18)
    cw = w - PAD * 2

    # ---------------- 性能监控：指标卡 ----------------
    # 设计稿为 4 列；本项目指标更多（含 GPU 利用率与固态温度），用 3 列 × 2 行
    C.section_title(surf, x, y, "性能监控")
    fs_w = C.btn_width("全屏模式", small=True)
    C.Btn(surf, x + cw - S(18) - fs_w, y - S(6), fs_w, S(30), "全屏模式",
          kind="primary", small=True,
          on_click=lambda: _open_fullscreen(surf.app))
    y += S(32)
    card_w = (cw - GAP * (COLS - 1)) / COLS
    card_h = S(147)                       # 与设计稿 .metric 内容高度一致
    surf.metrics = {}
    for i, spec in enumerate(_cards(snap)):
        key, label, value, unit, caption, color, values, state, line_color = spec
        row, col = divmod(i, COLS)
        mx = x + col * (card_w + GAP)
        my = y + row * (card_h + GAP)
        surf.metrics[key] = C.Metric(
            surf, mx, my, card_w, card_h, label, value, unit, caption,
            color=color, values=values, state=state, line_color=line_color)
    rows = (len(surf.metrics) + COLS - 1) // COLS
    y += rows * card_h + (rows - 1) * GAP + S(26)

    # ---------------- 系统资源：磁盘 + 运行状态 ----------------
    C.section_title(surf, x, y, "系统资源")
    y += S(32)
    half = (cw - GAP) / 2

    disks = (snap.get("disk") or [])[:4]
    st = snap.get("stat") or {}
    items = list(st.items())[:6] if st else [("正在读取…", "—")]
    n_rows = max(len(disks), len(items), 3)
    row_h = S(34)
    box_h = S(66) + n_rows * row_h + S(16)

    # 磁盘分区
    C.card(surf, x, y, half, box_h)
    cv.create_text(x + S(18), y + S(26), text="磁盘分区", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    if disks:
        cnt = f"{len(disks)} 个分区"
        tw = F.measure(cnt, F.tiny) + S(16)
        tx = x + S(18) + F.measure("磁盘分区", F.card_title) + S(10)
        round_rect(cv, tx, y + S(17), tx + tw, y + S(34), S(8), fill=T.TAG_BG)
        cv.create_text(tx + tw / 2, y + S(25.5), text=cnt, fill=T.TEXT3,
                       font=F.tiny)
    else:
        cv.create_text(x + S(18), y + S(70), text="正在读取磁盘信息…",
                       fill=T.TEXT3, font=F.label, anchor="w")

    bar_x = x + S(84)
    bar_w = max(S(40), half - S(84) - S(132))
    for i, d in enumerate(disks):
        ry = y + S(64) + i * row_h
        pct = int(d.get("pct") or 0)
        letter = str(d.get("letter", "—")).rstrip("\\")
        label = d.get("label") or ""
        cv.create_text(x + S(18), ry, text=f"{letter}: {label}" if label else f"{letter}:",
                       fill=T.TEXT2, font=F.label, anchor="w")
        progress(cv, bar_x, ry - S(3), bar_w, S(6), pct / 100.0, _disk_color(pct))
        cv.create_text(x + half - S(18), ry,
                       text=f"{d.get('used', '—')} / {d.get('total', '—')}",
                       fill=T.TEXT2, font=F.num, anchor="e")

    # 运行状态
    rx = x + half + GAP
    C.card(surf, rx, y, half, box_h)
    cv.create_text(rx + S(18), y + S(26), text="运行状态", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    for i, (lb, val) in enumerate(items):
        ry = y + S(64) + i * row_h
        cv.create_text(rx + S(18), ry, text=lb, fill=T.TEXT2,
                       font=F.label, anchor="w")
        cv.create_text(rx + half - S(18), ry, text=str(val), fill=T.TEXT,
                       font=F.num, anchor="e")
    y += box_h + S(26)

    # 执行日志已改为全局常驻底栏（shell.draw_logbar），不再属于本页内容
    return y
