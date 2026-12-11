# -*- coding: utf-8 -*-
"""页面：进程管理

展示系统当前进程（名称 / PID / 内存 / CPU 时间），支持强制结束。
数据后台采集；结束进程为高危操作，二次确认后执行。
"""
import threading

from ui import components as C
from ui import theme as T
from core.utils import fmt_size

S = T.S
PAD = T.PAD_PAGE

_state = {
    "procs": [],       # [{pid, name, cpu_s, mem_mb}] 按内存降序
    "busy": False,
    "loaded": False,
}


def _refresh(app):
    _state["busy"] = True
    app.request_redraw()

    def work():
        from core import processes as PC
        procs = PC.list_processes()
        _state["procs"] = procs
        _state["busy"] = False
        _state["loaded"] = True
        app.log(f"进程列表已刷新：共 {len(procs)} 个进程", "INFO")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


_SHOW_N = 60          # 列表最多展示的进程数


def _fmt_cpu(s):
    if s >= 3600:
        return f"{s / 3600:.1f}h"
    if s >= 60:
        return f"{s / 60:.1f}m"
    return f"{s:.1f}s"


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于进程数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _refresh(app)
    else:
        app.request_redraw(0)


def _ask_kill(app, pid, name):
    app.dialog(
        "结束进程",
        ["确定强制结束该进程吗？", (name, T.TEXT), (f"PID {pid}", T.TEXT3),
         ("强制结束可能导致数据丢失或系统不稳定", T.DANGER)],
        [("取消", "secondary", None),
         ("结束进程", "danger", lambda: _do_kill(app, pid, name))],
    )


def _do_kill(app, pid, name):
    def work():
        from core import processes as PC
        ok, msg = PC.kill_process(pid)
        app.log(f"{name} (PID {pid})：{msg}", "OK" if ok else "WARN")
        if ok:
            _state["procs"] = [p for p in _state["procs"]
                               if p["pid"] != pid]
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if not _state["loaded"] and not _state["busy"]:
        _refresh(app)

    procs = _state["procs"]
    total_mb = sum(p["mem_mb"] for p in procs)
    top = procs[0]["name"] if procs else "—"

    # ---------------- 统计条 ----------------
    stats = [(str(len(procs)), "进程总数", True),
             (fmt_size(total_mb * 1024 * 1024), "总内存占用", False),
             (top, "内存最大进程", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    # ---------------- 标题 + 刷新 ----------------
    C.section_title(surf, x, y, "进程列表")
    refresh_w = S(116)
    C.static_btn(surf, x + cw - S(16) - refresh_w, y - S(6), refresh_w, S(30),
                 "刷新中…" if _state["busy"] else "刷新进程", "primary", small=True,
                 on_click=lambda: _refresh(app))
    y += S(38)

    # ---------------- 表头 ----------------
    head_h = S(28)
    col_name = cw - S(320)                    # 进程名
    cv.create_text(x, y, text="进程名称", fill=T.TEXT3, font=F.table_head,
                   anchor="w")
    cv.create_text(x + col_name, y, text="PID", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(x + col_name + S(80), y, text="内存", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(x + col_name + S(170), y, text="CPU 时间", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    y += head_h

    row_h = S(36)
    rows = procs[:_SHOW_N]
    if _state["busy"]:
        C.loading_dots(surf, x + S(4), y + S(16), sub="正在读取进程列表…")
        y += S(70)
    elif not rows:
        cv.create_text(x + S(4), y + S(24), text="无进程数据",
                       fill=T.TEXT3, font=F.note, anchor="w")
        y += S(70)
    else:
        for i, p in enumerate(rows):
            ry = y + i * row_h
            if i:
                cv.create_line(x, ry, x + cw, ry, fill=T.LINE)
            name = C._ellipsize(p["name"], F.table, col_name - S(12))
            cv.create_text(x + S(4), ry + row_h / 2, text=name, fill=T.TEXT,
                           font=F.table, anchor="w")
            cv.create_text(x + col_name, ry + row_h / 2, text=str(p["pid"]),
                           fill=T.TEXT2, font=F.num, anchor="w")
            cv.create_text(x + col_name + S(80), ry + row_h / 2,
                           text=f"{p['mem_mb']:.1f} MB", fill=T.TEXT2,
                           font=F.num, anchor="e")
            cv.create_text(x + col_name + S(170), ry + row_h / 2,
                           text=_fmt_cpu(p["cpu_s"]), fill=T.TEXT3,
                           font=F.num, anchor="e")
            C.static_btn(surf, x + cw - S(72), ry + S(5), S(64), S(26),
                         "结束", "danger", small=True,
                         on_click=lambda p=p:
                             _ask_kill(app, p["pid"], p["name"]))
        y += len(rows) * row_h

    y += S(22)
    return y