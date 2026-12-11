# -*- coding: utf-8 -*-
"""页面：数据恢复

封装微软 Windows File Recovery（winfr）。选择源盘、目标盘、扫描模式与
文件类型后执行恢复；恢复结果落到目标盘的 Recovery_* 文件夹，可一键跳转查看。

恢复为耗时且需管理员权限的操作，执行前二次确认；扫描在后台线程进行，
进度由回调更新（后台仅置标志，主线程 after 循环重绘）。
"""
import os
import threading

from ui import components as C
from ui import theme as T
from core.recover import FILE_TYPES

S = T.S
PAD = T.PAD_PAGE

_state = {
    "drives": [],        # [{letter, label, total, free, pct}]
    "loading": False,
    "winfr": True,       # winfr 是否已安装（保留文件名/目录结构，更强）
    "photorec": True,    # 内置 PhotoRec 是否可用（离线兜底，文件名会重新编号）
    "installing": False,  # 正在自动安装引擎
    "install_msg": "",    # 安装过程回显
    "source": None,      # 源盘 letter，如 "C:"
    "dest": None,        # 目标盘 letter
    "mode": "quick",     # quick / deep
    "types": set(),      # 选中的文件类型；空 = 恢复全部
    "running": False,
    "status": "",
    "done": False,
    "result_dir": "",
    "result_msg": "",
}

_MODE_LABEL = {"quick": "快速扫描", "deep": "深度扫描"}
_MODE_TABS = ["快速扫描（最近删除）", "深度扫描（久删/格式化后）"]
_TYPE_KEYS = list(FILE_TYPES.keys())


def _load(app):
    if _state["loading"]:
        return
    _state["loading"] = True

    def work():
        from core import recover as RC
        _state["drives"] = RC.list_drives()
        ok, _p = RC.winfr_available()
        _state["winfr"] = ok
        pok, _pe = RC.photorec_available()
        _state["photorec"] = pok
        _state["loading"] = False
        # 默认选第一个盘为源盘，第二个盘（若存在）为目标盘
        d = _state["drives"]
        if not _state["source"] and d:
            _state["source"] = d[0]["letter"]
        if not _state["dest"]:
            _state["dest"] = next((x["letter"] for x in d
                                   if x["letter"] != _state["source"]), None)
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    if _state["loading"] or _state["running"]:
        return
    if not _state["drives"]:
        _load(app)
    else:
        app.request_redraw(0)


def _drive_label(letter):
    d = next((x for x in _state["drives"] if x["letter"] == letter), None)
    if not d:
        return letter
    if d["label"]:
        return f"{letter} {d['label']}"
    return letter


def _src_chip(app, letter):
    if _state["source"] == letter:
        return
    _state["source"] = letter
    if _state["dest"] == letter:
        _state["dest"] = None
    app.request_redraw()


def _dst_chip(app, letter):
    if letter == _state["source"]:
        return
    _state["dest"] = letter
    app.request_redraw()


def _pick_mode(app, idx):
    _state["mode"] = "quick" if idx == 0 else "deep"
    app.request_redraw()


def _toggle_type(app, key):
    if key in _state["types"]:
        _state["types"].discard(key)
    else:
        _state["types"].add(key)
    app.request_redraw()


def _open_store(app):
    try:
        os.startfile("ms-windows-store://search/?query=Windows%20File%20Recovery")
    except Exception as e:
        app.log(f"打开商店失败：{e}", "ERROR")


def _install(app):
    if _state["installing"]:
        return
    app.dialog(
        "安装恢复引擎",
        ["将自动下载并安装 Microsoft 的 Windows File Recovery（免费）。",
         ("安装需要联网，可能需要几分钟。", T.TEXT3)],
        [("取消", "secondary", None),
         ("开始安装", "primary", lambda: _do_install(app))],
    )


def _do_install(app):
    _state["installing"] = True
    _state["install_msg"] = ""
    app.request_redraw()

    def on_progress(t):
        _state["install_msg"] = t

    def work():
        from core import recover as RC
        ok, msg = RC.install_winfr(on_progress=on_progress)
        ok2, _p = RC.winfr_available()
        _state["installing"] = False
        _state["install_msg"] = ""
        _state["winfr"] = ok2
        app.log(f"恢复引擎安装：{msg}", "OK" if ok else "WARN")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def _open_result(app):
    p = _state["result_dir"]
    if p and os.path.isdir(p):
        try:
            os.startfile(p)
        except Exception as e:
            app.log(f"打开目录失败：{e}", "ERROR")


def _start(app):
    if _state["running"]:
        return
    if not _state["source"] or not _state["dest"]:
        app.dialog("提示", ["请先选择源盘与目标盘。"],
                   [("知道了", "primary", None)])
        return
    if _state["source"] == _state["dest"]:
        app.dialog("提示", ["源盘与目标盘不能是同一个盘。"],
                   [("知道了", "primary", None)])
        return
    if not _state["winfr"] and not _state["photorec"]:
        app.dialog(
            "缺少恢复引擎",
            ["当前两种恢复引擎都不可用：",
             (" · Windows File Recovery（保留文件名，推荐）", T.TEXT3),
             (" · 内置 PhotoRec 引擎（离线兜底）", T.TEXT3),
             ("可一键自动下载安装 Windows File Recovery（免费）。", T.TEXT3)],
            [("去商店", "secondary", lambda: _open_store(app)),
             ("一键安装", "primary", lambda: _install(app))],
        )
        return

    type_txt = "、".join(_state["types"]) if _state["types"] else "全部类型"
    if _state["winfr"]:
        engine_line = "引擎：Windows File Recovery（保留文件名与目录结构）"
    else:
        engine_line = "引擎：内置 PhotoRec（离线兜底，文件名将重新编号）"
        type_txt = "全部类型（内置引擎不支持类型过滤）"
    app.dialog(
        "开始数据恢复",
        [(f"源盘 {_state['source']} → 目标盘 {_state['dest']}", T.TEXT),
         (engine_line, T.TEXT3),
         (f"模式：{_MODE_LABEL[_state['mode']]}　类型：{type_txt}", T.TEXT3),
         ("扫描期间请勿再向源盘写入任何数据", T.WARN),
         ("深度扫描可能耗时较长", T.TEXT3)],
        [("取消", "secondary", None),
         ("开始恢复", "danger", lambda: _do_start(app))],
    )


def _do_start(app):
    _state["running"] = True
    _state["done"] = False
    _state["status"] = "正在启动恢复引擎…"
    _state["result_dir"] = ""
    _state["result_msg"] = ""
    app.request_redraw()

    filters = None
    if _state["types"]:
        filters = [ext for k in _state["types"] for ext in FILE_TYPES[k]]

    def on_progress(percent, tail):
        if tail:
            _state["status"] = tail[-60:]

    def work():
        from core import recover as RC
        ok, recdir, msg = RC.run_recover(
            _state["source"], _state["dest"], _state["mode"], filters,
            on_progress=on_progress)

        _state["running"] = False
        _state["done"] = ok
        _state["result_dir"] = recdir
        _state["result_msg"] = msg
        app.log(f"数据恢复：{msg}", "OK" if ok else "WARN")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def _chips(surf, x, y, w, labels, selected, on_pick, chip_w=None, chip_h=None):
    """一行多选 chips，超出宽度自动换行，返回底部 y。"""
    chip_w = chip_w or S(64)
    chip_h = chip_h or S(34)
    gap = S(10)
    cx, cy = x, y
    for lb in labels:
        if cx + chip_w > x + w and cx > x:
            cx = x
            cy += chip_h + gap
        C.static_btn(surf, cx, cy, chip_w, chip_h, lb,
                     "primary" if selected(lb) else "secondary",
                     small=False, on_click=lambda l=lb: on_pick(l))
        cx += chip_w + gap
    return cy + chip_h


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if not _state["drives"] and not _state["loading"]:
        _load(app)

    drives = _state["drives"]
    src = _state["source"]
    dst = _state["dest"]
    src_label = _drive_label(src) if src else "未选择"
    type_n = len(_state["types"]) if _state["types"] else "全部"

    stats = [(str(len(drives)), "检测到磁盘", True),
             (src, "源盘", False),
             (_MODE_LABEL[_state["mode"]], "模式", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    if not _state["loading"]:
        if _state["winfr"]:
            banner_fill, banner_color = T.OK_BG, T.OK
            line1 = "当前引擎：Windows File Recovery（保留文件名，更强）"
            line2 = ""
            show_install = False
        elif _state["photorec"]:
            banner_fill, banner_color = T.WARN_BG, T.WARN
            line1 = "当前引擎：内置 PhotoRec（离线兜底）"
            line2 = "文件名将重新编号；安装 Windows File Recovery 可保留文件名与目录结构"
            show_install = True
        else:
            banner_fill, banner_color = T.DANGER_BG2, T.DANGER
            line1 = "未检测到恢复引擎"
            line2 = "可一键自动下载安装 Windows File Recovery（免费）"
            show_install = True

        bh = S(52)
        C.card(surf, x, y, cw, bh, fill=banner_fill)
        if _state["installing"]:
            line1 = "正在安装恢复引擎…"
            line2 = _state["install_msg"] or line2
        cv.create_text(x + S(16), y + S(16), text=line1,
                       fill=banner_color, font=F.label, anchor="w")
        if line2:
            cv.create_text(x + S(16), y + S(34), text=line2[-48:],
                           fill=T.TEXT3, font=F.caption, anchor="w")
        if show_install:
            C.static_btn(surf, x + cw - S(118) - S(12), y + S(11), S(118), S(30),
                         "安装中…" if _state["installing"] else "安装 winfr",
                         "primary", small=True, on_click=lambda: _install(app))
        y += bh + S(18)

    # ---------------- 源盘 ----------------
    C.section_title(surf, x, y, f"1. 源盘（丢失文件所在盘）　当前：{src_label}")
    y += S(32)
    if drives:
        labels = [d["letter"] for d in drives]
        y = _chips(surf, x, y, cw, labels,
                   lambda l: l == src, lambda l: _src_chip(app, l)) + S(18)
    else:
        if _state["loading"]:
            cv.create_text(x + S(4), y, text="正在检测磁盘…", fill=T.TEXT3,
                           font=F.note, anchor="w")
            y += S(30)
        else:
            cv.create_text(x + S(4), y, text="未检测到磁盘", fill=T.TEXT3,
                           font=F.note, anchor="w")
            y += S(30)

    # ---------------- 目标盘 ----------------
    C.section_title(surf, x, y,
                    f"2. 目标盘（保存结果，须 ≠ 源盘）　当前：{_drive_label(dst) if dst else '未选择'}")
    y += S(32)
    if drives:
        labels = [d["letter"] for d in drives if d["letter"] != src]
        if labels:
            y = _chips(surf, x, y, cw, labels,
                       lambda l: l == dst, lambda l: _dst_chip(app, l)) + S(18)
        else:
            cv.create_text(x + S(4), y, text="无可用目标盘", fill=T.WARN,
                           font=F.note, anchor="w")
            y += S(30)

    # ---------------- 扫描模式 ----------------
    C.section_title(surf, x, y, "3. 扫描模式")
    y += S(32)
    active = 0 if _state["mode"] == "quick" else 1
    C.tabs(surf, x, y, _MODE_TABS, active=active, on_pick=lambda i: _pick_mode(app, i))
    y += S(29) + S(18)

    # ---------------- 文件类型 ----------------
    C.section_title(surf, x, y,
                    f"4. 文件类型　已选：{type_n}（不选则恢复全部）")
    y += S(32)
    labels = ["全部"] + _TYPE_KEYS
    y = _chips(surf, x, y, cw, labels,
               lambda l: (l == "全部" and not _state["types"])
               or (l != "全部" and l in _state["types"]),
               lambda l: _pick_type(app, l), chip_w=S(72)) + S(18)

    # ---------------- 操作区 ----------------
    bh = S(64)
    C.card(surf, x, y, cw, bh)
    inx, iny = x + S(16), y + S(18)
    C.static_btn(surf, inx, iny, S(120), S(32),
                 "扫描中…" if _state["running"] else "开始恢复",
                 "danger" if not _state["running"] else "secondary",
                 small=False, on_click=lambda: _start(app))
    if _state["done"] and _state["result_dir"]:
        C.static_btn(surf, inx + S(132), iny, S(140), S(32), "打开恢复文件夹",
                     "primary", small=False, on_click=lambda: _open_result(app))
    y += bh + S(18)

    # ---------------- 进度 / 结果 ----------------
    if _state["running"]:
        C.loading_dots(surf, x + S(4), y,
                       sub=lambda: _state["status"] or "正在恢复…")
        y += S(60)
    elif _state["done"]:
        cv.create_text(x + S(4), y + S(10),
                       text=(_state["result_msg"] or "恢复完成"),
                       fill=T.OK, font=F.label, anchor="w")
        y += S(40)

    y += S(22)
    return y


def _pick_type(app, label):
    if label == "全部":
        _state["types"].clear()
    else:
        if label in _state["types"]:
            _state["types"].discard(label)
        else:
            _state["types"].add(label)
    app.request_redraw()