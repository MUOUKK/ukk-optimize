# -*- coding: utf-8 -*-
"""页面：服务管理

管理系统服务启动类型：筛选（全部/运行中/已停止/自动/手动/已禁用）+ 表格操作。
数据与操作映射 core.performance：list_services() / set_service()。

服务总数数百项，表格只渲染前 MAX_ROWS 行（页面可滚动，避免单帧过重）。
"""
import threading

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

MAX_ROWS = 50

FILTERS = ["全部", "运行中", "已停止", "自动", "手动", "已禁用"]

_state = {"items": [], "loaded": False, "busy": "", "flt": 0, "q": ""}


def _load(app):
    if _state["busy"]:
        return
    _state["busy"] = "load"
    app.request_redraw()

    def work():
        from core import performance as P
        try:
            _state["items"] = P.list_services() or []
        except Exception as e:
            app.log(f"服务列表获取失败: {e}", "ERROR")
            _state["items"] = []
        _state["loaded"] = True
        _state["busy"] = ""
        app.log(f"服务列表已刷新：共 {len(_state['items'])} 项", "INFO")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于服务数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _load(app)
    else:
        app.request_redraw(0)


def _set_service(app, name, disable):
    def go():
        if _state["busy"]:
            return
        _state["busy"] = name
        app.request_redraw()

        def work():
            from core import performance as P
            try:
                ok, msg = P.set_service(name, disable)
                app.log(f"服务 · {name}：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"服务 · {name}：操作异常 {e}", "ERROR")
            _state["busy"] = ""
            _load(app)

        threading.Thread(target=work, daemon=True).start()

    if disable:
        app.dialog(
            f"确认停止服务 · {name}",
            [("该服务将被停止并改为「已禁用」，关键系统服务禁用可能导致系统异常。",
              T.WARN)],
            [("取消", "secondary", None),
             ("确认停止", "danger", go)],
        )
    else:
        go()


def _filtered():
    flt = FILTERS[_state["flt"]]
    items = _state["items"]
    if flt == "运行中":
        items = [s for s in items if s.get("status") == "Running"]
    elif flt == "已停止":
        items = [s for s in items if s.get("status") != "Running"]
    elif flt in ("自动", "手动", "已禁用"):
        key = {"自动": "Auto", "手动": "Manual", "已禁用": "Disabled"}[flt]
        items = [s for s in items if s.get("start") == key]
    q = _state["q"].strip().lower()
    if q:
        items = [s for s in items
                 if q in s.get("name", "").lower()
                 or q in s.get("display", "").lower()]
    return items


_CN_STATUS = {"Running": "运行中", "Stopped": "已停止"}
_CN_START = {"Auto": "自动", "Manual": "手动", "Disabled": "已禁用",
             "Boot": "系统", "System": "系统"}


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if not _state["loaded"] and not _state["busy"]:
        _load(app)

    # ---------------- 筛选标签 ----------------
    th = C.tabs(surf, x, y, FILTERS, active=_state["flt"],
                on_pick=lambda i: (_state.update(flt=i),
                                   app.request_redraw()))
    y += th + S(16)

    # ---------------- 统计条 ----------------
    items = _state["items"]
    n_run = sum(1 for s in items if s.get("status") == "Running")
    stats = [(str(len(items)), "服务总数", True),
             (str(n_run), "运行中", False),
             (str(len(items) - n_run), "已停止", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    bx = x + cw - S(18)
    bw = C.btn_width("刷新")
    C.Btn(surf, bx - bw, y + (bar_h - S(29)) / 2, bw, S(29), "刷新",
          kind="secondary", on_click=lambda: _load(app))
    y += bar_h + S(18)

    # ---------------- 列表 ----------------
    shown = _filtered()
    right = (f"共 {len(shown)} 项"
             + (f" · 仅显示前 {MAX_ROWS} 项" if len(shown) > MAX_ROWS else ""))
    C.section_title(surf, x, y, "服务列表", right=right, right_x=x + cw)
    y += S(32)

    if _state["busy"] == "load":
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        C.loading_dots(surf, x + S(24), y + S(46), sub="正在读取服务列表…")
        y += box_h + S(16)
    elif not shown:
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        cv.create_text(x + cw / 2, y + box_h / 2,
                       text="当前筛选条件下无服务。",
                       fill=T.TEXT3, font=F.label)
        y += box_h + S(16)
    else:
        y += _table(surf, x, y, cw, shown[:MAX_ROWS], app)

    cv.create_text(x, y + S(8),
                   text="说明：禁用服务会停止并改为「已禁用」；启用按自动类型恢复并尝试启动。"
                        "关键系统服务（RPC、DcomLaunch 等）禁用可能导致系统异常，请谨慎操作。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(32)

    return y


def _table(surf, x, y, cw, items, app):
    cv = surf.cv
    F = T.fonts()

    col_op = S(70)
    col_start = S(84)
    col_st = S(84)
    op_r = x + cw - S(12)
    start_r = op_r - col_op - S(6)
    st_r = start_r - col_start - S(6)
    name_r = st_r - col_st - S(6)
    name_x = x + S(14)
    head_h = S(34)
    row_h = S(38)

    table_h = head_h + len(items) * row_h
    round_rect(cv, x, y, x + cw, y + table_h, T.R_CARD, fill=T.CARD,
               outline=T.LINE)
    cv.create_rectangle(x + 1, y + 1, x + cw - 1, y + head_h - 1, fill=T.SUNKEN)
    cv.create_line(x + 1, y + head_h, x + cw - 1, y + head_h, fill=T.LINE2)

    hy = y + head_h / 2
    cv.create_text(name_x, hy, text="服务", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(name_r, hy, text="显示名称", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(st_r, hy, text="状态", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(start_r, hy, text="启动类型", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(op_r, hy, text="操作", fill=T.TEXT3,
                   font=F.table_head, anchor="e")

    max_name_w = name_r - name_x - S(14)
    for i, s in enumerate(items):
        ry = y + head_h + i * row_h
        if i:
            cv.create_line(x + 1, ry, x + cw - 1, ry, fill=T.LINE)
        cy = ry + row_h / 2
        running = s.get("status") == "Running"
        nm = s.get("name", "")
        disp = s.get("display", "") or nm

        cv.create_text(name_x, cy,
                       text=C._ellipsize(nm, (F.ui_family, -T._s(11.5), "bold"),
                                         max_name_w * 0.4),
                       fill=T.TEXT,
                       font=(F.ui_family, -T._s(11.5), "bold"), anchor="w")
        cv.create_text(name_r, cy,
                       text=C._ellipsize(disp, F.label, max_name_w * 0.58),
                       fill=T.TEXT2, font=F.label, anchor="e")
        if running:
            C.result_tag(surf, st_r, cy, "运行中", anchor="e", level=0)
        else:
            C.result_tag(surf, st_r, cy, "已停止", anchor="e", level=3)
        cv.create_text(start_r, cy,
                       text=_CN_START.get(s.get("start", ""), s.get("start", "—")),
                       fill=T.TEXT2, font=F.label, anchor="e")

        label = "停止" if running else "启动"
        bw = C.btn_width(label, small=True)
        C.static_btn(surf, op_r - bw, cy - S(13), bw, S(25), label,
                     kind="ghost" if running else "secondary", small=True,
                     on_click=lambda n=nm, r=running: _set_service(app, n, r))
    return table_h + S(16)
