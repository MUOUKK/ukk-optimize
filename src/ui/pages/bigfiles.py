# -*- coding: utf-8 -*-
"""页面：大文件管理

按磁盘扫描占用空间最大的文件，逐项删除以释放空间。
扫描为整盘遍历，后台线程执行，不阻塞界面；删除为高危操作，二次确认。
"""
import os
import threading
import time

from ui import components as C
from ui import theme as T
from core.utils import fmt_size

S = T.S
PAD = T.PAD_PAGE

_state = {
    "drives": [],        # [(盘符, 总字节, 可用字节)]
    "loaded": False,
    "sel": "",           # 当前选中盘符，如 "C:"
    "files": [],         # [(路径, 字节数)] 按大小降序
    "busy": False,
    "scanned": False,
    "elapsed": 0.0,
    "cancel": False,     # 扫描取消标志（后台线程读，主线程写）
    "scanned_n": 0,      # 已遍历的文件数（扫描进度反馈）
}

_MIN_MB = 100           # 默认只统计 >= 100MB 的文件
_SHOW_N = 50            # 列表最多展示的行数


def _ensure_drives(app):
    if _state["loaded"]:
        return
    _state["loaded"] = True

    def work():
        from core import bigfiles as BF
        drives = BF.list_drives()
        _state["drives"] = drives
        if drives and not _state["sel"]:
            _state["sel"] = drives[0][0] + ":"
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于磁盘列表到位"""
    if not _state["loaded"]:
        _ensure_drives(app)
    elif _state["drives"]:
        app.request_redraw(0)


def _start_scan(app, letter):
    _state["sel"] = letter + ":"
    _state["busy"] = True
    _state["scanned"] = False
    _state["files"] = []
    _state["cancel"] = False
    _state["scanned_n"] = 0
    app.request_redraw()

    def work():
        from core import bigfiles as BF
        t0 = time.time()

        def prog(n):
            _state["scanned_n"] = n
            app.request_redraw()

        def cancelled():
            return _state["cancel"]

        files = BF.scan(letter + ":\\", top_n=200,
                        min_size=_MIN_MB * 1024 * 1024,
                        should_cancel=cancelled, on_progress=prog)
        _state["files"] = files
        _state["elapsed"] = time.time() - t0
        _state["busy"] = False
        if _state["cancel"]:
            _state["scanned"] = False
            app.log(f"大文件扫描已取消：找到 {len(files)} 个 ≥ {_MIN_MB}MB 文件，"
                    f"已遍历 {_state['scanned_n']} 个", "WARN")
        else:
            _state["scanned"] = True
            app.log(f"大文件扫描完成：{len(files)} 个 ≥ {_MIN_MB}MB 文件，"
                    f"耗时 {_state['elapsed']:.1f}s", "OK")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def _cancel_scan(app):
    _state["cancel"] = True
    app.request_redraw()


def _ask_delete(app, path, size):
    name = os.path.basename(path)
    app.dialog(
        "删除大文件",
        ["确定永久删除该文件吗？", (name, T.TEXT), (fmt_size(size), T.TEXT3),
         ("删除后不可恢复", T.DANGER)],
        [("取消", "secondary", None),
         ("删除", "danger", lambda: _do_delete(app, path))],
    )


def _do_delete(app, path):
    def work():
        from core import bigfiles as BF
        ok, msg = BF.delete_file(path)
        if ok:
            _state["files"] = [(p, s) for p, s in _state["files"] if p != path]
        app.log(f"{os.path.basename(path)}：{msg}", "OK" if ok else "WARN")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    _ensure_drives(app)
    st = _state
    files = st["files"]
    total_bytes = sum(sz for _, sz in files)

    # ---------------- 统计条 ----------------
    stats = [(str(len(files)), "大文件", True),
             (fmt_size(total_bytes), "占用空间", False),
             (st["sel"] or "—", "扫描位置", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    # ---------------- 扫描位置卡片 ----------------
    card_h = S(88)
    C.card(surf, x, y, cw, card_h)
    inx, iny = x + S(16), y + S(12)
    C.section_title(surf, inx, iny, "扫描位置",
                    right=f"仅统计 ≥ {_MIN_MB} MB 的文件",
                    right_x=x + cw - S(16))
    iny += S(30)
    bx = inx
    for letter, total, free in st["drives"]:
        on = st["sel"] == letter + ":"
        w_btn = S(96)
        C.static_btn(surf, bx, iny, w_btn, S(30),
                     f"{letter}:  {fmt_size(free)}", "primary" if on else "secondary",
                     small=True,
                     on_click=lambda lt=letter: _start_scan(app, lt))
        bx += w_btn + S(8)
    # 扫描按钮（右对齐）；扫描中变为「取消扫描」
    if st["sel"]:
        scan_w = S(120)
        if st["busy"]:
            C.static_btn(surf, x + cw - S(16) - scan_w, iny, scan_w, S(30),
                         "取消扫描", "danger", small=True,
                         on_click=lambda: _cancel_scan(app))
        else:
            C.static_btn(surf, x + cw - S(16) - scan_w, iny, scan_w, S(30),
                         "重新扫描" if st["scanned"] else "立即扫描", "primary",
                         small=True,
                         on_click=lambda: _start_scan(app, st["sel"].rstrip(":")))
    y += card_h + S(18)

    # ---------------- 列表卡片 ----------------
    title = "大文件列表"
    if st["busy"]:
        title += ("（扫描中 · 已遍历 %d 个文件…）" % st["scanned_n"]
                  if st["scanned_n"] else "（扫描中…）")
    C.section_title(surf, x, y, title,
                    right=(f"耗时 {st['elapsed']:.1f}s · 显示前 {_SHOW_N} 个"
                           if st["scanned"] else ""),
                    right_x=x + cw)
    y += S(30)

    # 表头
    head_h = S(28)
    col_path = cw - S(150) - S(90)          # 路径列宽
    cv.create_text(x, y, text="文件路径", fill=T.TEXT3, font=F.table_head,
                   anchor="w")
    cv.create_text(x + col_path + S(16), y, text="大小", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    y += head_h

    row_h = S(38)
    rows = files[:_SHOW_N] if files else []
    if not rows:
        cv.create_text(x + S(4), y + S(24),
                       text="尚未扫描，点击上方盘符开始。" if not st["busy"]
                       else "正在遍历磁盘，请稍候…",
                       fill=T.TEXT3, font=F.note, anchor="w")
        y += S(70)
    else:
        for i, (path, size) in enumerate(rows):
            ry = y + i * row_h
            if i:
                cv.create_line(x, ry, x + cw, ry, fill=T.LINE)
            name = os.path.basename(path)
            folder = os.path.dirname(path)
            # 路径：文件夹(次要色) + 文件名(主色)，过长省略
            disp = C._ellipsize(folder + "\\", F.caption, col_path - S(40)) \
                + name
            disp = C._ellipsize(disp, F.table, col_path - S(8))
            cv.create_text(x + S(4), ry + row_h / 2, text=disp, fill=T.TEXT,
                           font=F.table, anchor="w")
            cv.create_text(x + col_path + S(16), ry + row_h / 2,
                           text=fmt_size(size), fill=T.TEXT2, font=F.num,
                           anchor="w")
            # 删除按钮
            C.static_btn(surf, x + cw - S(72), ry + S(6), S(64), S(26),
                         "删除", "danger", small=True,
                         on_click=lambda p=path, s=size:
                             _ask_delete(app, p, s))
        y += len(rows) * row_h

    y += S(22)
    return y