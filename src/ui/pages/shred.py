# -*- coding: utf-8 -*-
"""页面：文件粉碎

选择文件后多轮覆写并删除，使其难以恢复。粉碎为高危且不可逆操作，
执行前二次确认；覆写为耗时任务，后台线程执行。
"""
import os
import threading

from ui import components as C
from ui import theme as T
from core.utils import fmt_size

S = T.S
PAD = T.PAD_PAGE

# files: [path, size, status, msg?]  status: pending / shredding / done / failed
_state = {"files": [], "busy": False}

_STATUS_TEXT = {"pending": "待粉碎", "shredding": "粉碎中…",
                "done": "已删除", "failed": "失败"}


def _pick_files(app):
    try:
        from tkinter import filedialog
        paths = filedialog.askopenfilenames(parent=app.root,
                                            title="选择要粉碎的文件")
    except Exception:
        return
    exist = [f[0] for f in _state["files"]]
    for p in paths:
        if p in exist:
            continue
        try:
            size = os.path.getsize(p)
        except OSError:
            size = 0
        _state["files"].append([p, size, "pending"])
        exist.append(p)
    app.request_redraw()


def _remove(app, path):
    _state["files"] = [f for f in _state["files"] if f[0] != path]
    app.request_redraw()


def _clear(app):
    _state["files"] = []
    app.request_redraw()


def _shred_all(app):
    if _state["busy"]:
        return
    pending = [f for f in _state["files"] if f[2] == "pending"]
    if not pending:
        return
    total = sum(f[1] for f in pending)
    app.dialog(
        "粉碎所选文件",
        [f"确定粉碎并删除 {len(pending)} 个文件吗？",
         (f"合计 {fmt_size(total)}", T.TEXT), ("粉碎后无法恢复", T.DANGER)],
        [("取消", "secondary", None),
         ("粉碎", "danger", lambda: _do_shred(app, pending))],
    )


def _do_shred(app, pending):
    _state["busy"] = True
    for f in pending:
        f[2] = "shredding"
    app.request_redraw()

    def work():
        from core import shred as SH
        for f in pending:
            good, msg = SH.shred_file(f[0])
            f[2] = "done" if good else "failed"
            f.append(msg)
        _state["busy"] = False
        app.log("文件粉碎完成", "OK")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    files = _state["files"]
    total = sum(f[1] for f in files)
    done = sum(1 for f in files if f[2] == "done")

    stats = [(str(len(files)), "已选文件", True),
             (fmt_size(total), "合计大小", False),
             (f"{done} 已删除" if done else "三轮覆写", "粉碎方式", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    # ---------------- 操作区 ----------------
    card_h = S(64)
    C.card(surf, x, y, cw, card_h)
    inx, iny = x + S(16), y + S(18)
    C.static_btn(surf, inx, iny, S(110), S(32), "添加文件", "primary",
                 small=False, on_click=lambda: _pick_files(app))
    C.static_btn(surf, inx + S(120), iny, S(110), S(32), "粉碎所选", "danger",
                 small=False, on_click=lambda: _shred_all(app))
    C.static_btn(surf, inx + S(240), iny, S(90), S(32), "清空列表", "ghost",
                 small=False, on_click=lambda: _clear(app))
    y += card_h + S(18)

    # ---------------- 列表 ----------------
    C.section_title(surf, x, y, "待粉碎文件",
                    right="粉碎中…" if _state["busy"] else "",
                    right_x=x + cw)
    y += S(30)

    head_h = S(28)
    col_path = cw - S(160) - S(150)
    cv.create_text(x, y, text="文件", fill=T.TEXT3, font=F.table_head,
                   anchor="w")
    cv.create_text(x + col_path + S(16), y, text="大小", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(x + col_path + S(130), y, text="状态", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    y += head_h

    row_h = S(40)
    if not files:
        cv.create_text(x + S(4), y + S(24),
                       text="尚未添加文件，点击「添加文件」选择要粉碎的文件。",
                       fill=T.TEXT3, font=F.note, anchor="w")
        y += S(70)
    else:
        for i, f in enumerate(files):
            ry = y + i * row_h
            if i:
                cv.create_line(x, ry, x + cw, ry, fill=T.LINE)
            path, size, status = f[0], f[1], f[2]
            if len(f) > 3:
                status_text = f[3] if status == "failed" else _STATUS_TEXT.get(status, status)
            else:
                status_text = _STATUS_TEXT.get(status, status)
            disp = C._ellipsize(path, F.table, col_path - S(12))
            cv.create_text(x + S(4), ry + row_h / 2, text=disp, fill=T.TEXT,
                           font=F.table, anchor="w")
            cv.create_text(x + col_path + S(16), ry + row_h / 2,
                           text=fmt_size(size), fill=T.TEXT2, font=F.num,
                           anchor="w")
            sc = T.OK if status == "done" else (T.DANGER if status == "failed"
                                                else T.TEXT2)
            cv.create_text(x + col_path + S(130), ry + row_h / 2,
                           text=status_text, fill=sc, font=F.caption,
                           anchor="w")
            if status in ("pending", "done", "failed"):
                C.static_btn(surf, x + cw - S(72), ry + S(7), S(64), S(26),
                             "移除", "ghost", small=True,
                             on_click=lambda p=path: _remove(app, p))
        y += len(files) * row_h

    y += S(22)
    return y