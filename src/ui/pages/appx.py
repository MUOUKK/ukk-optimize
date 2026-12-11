# -*- coding: utf-8 -*-
"""页面：Appx 应用卸载

列出当前系统安装的 UWP/商店应用，支持逐个卸载。
卸载为不可逆操作，执行前二次确认；卸载后台执行。
"""
import threading

from ui import components as C
from ui import theme as T

S = T.S
PAD = T.PAD_PAGE

_state = {"apps": [], "busy": False, "loaded": False}


def _refresh(app):
    _state["busy"] = True
    app.request_redraw()

    def work():
        from core import appx as AX
        apps = AX.list_appx()
        _state["apps"] = apps
        _state["busy"] = False
        _state["loaded"] = True
        app.log(f"应用列表已刷新：共 {len(apps)} 个", "INFO")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于应用数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _refresh(app)
    else:
        app.request_redraw(0)


def _ask_remove(app, item):
    app.dialog(
        "卸载应用",
        ["确定卸载该应用吗？", (item["name"], T.TEXT),
         (f"版本 {item['version']}", T.TEXT3), ("卸载后不可恢复", T.DANGER)],
        [("取消", "secondary", None),
         ("卸载", "danger", lambda: _do_remove(app, item))],
    )


def _do_remove(app, item):
    def work():
        from core import appx as AX
        ok, msg = AX.remove_appx(item["package"])
        app.log(f"{item['name']}：{msg}", "OK" if ok else "WARN")
        if ok:
            _state["apps"] = [a for a in _state["apps"]
                              if a["package"] != item["package"]]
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

    apps = _state["apps"]

    stats = [(str(len(apps)), "已安装应用", True),
             ("UWP / 商店", "类型", False),
             ("逐个卸载", "操作方式", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    C.section_title(surf, x, y, "应用列表")
    refresh_w = S(116)
    C.static_btn(surf, x + cw - S(16) - refresh_w, y - S(6), refresh_w, S(30),
                 "刷新中…" if _state["busy"] else "刷新列表", "primary", small=True,
                 on_click=lambda: _refresh(app))
    y += S(38)

    head_h = S(28)
    col_name = cw - S(200) - S(90)
    cv.create_text(x, y, text="应用名称", fill=T.TEXT3, font=F.table_head,
                   anchor="w")
    cv.create_text(x + col_name, y, text="版本", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    y += head_h

    row_h = S(36)
    if _state["busy"]:
        C.loading_dots(surf, x + S(4), y + S(16), sub="正在读取应用列表…")
        y += S(70)
    elif not apps:
        cv.create_text(x + S(4), y + S(24), text="未找到应用",
                       fill=T.TEXT3, font=F.note, anchor="w")
        y += S(70)
    else:
        for i, a in enumerate(apps):
            ry = y + i * row_h
            if i:
                cv.create_line(x, ry, x + cw, ry, fill=T.LINE)
            name = C._ellipsize(a["name"], F.table, col_name - S(12))
            cv.create_text(x + S(4), ry + row_h / 2, text=name, fill=T.TEXT,
                           font=F.table, anchor="w")
            cv.create_text(x + col_name, ry + row_h / 2, text=a["version"],
                           fill=T.TEXT2, font=F.num, anchor="w")
            C.static_btn(surf, x + cw - S(72), ry + S(5), S(64), S(26),
                         "卸载", "danger", small=True,
                         on_click=lambda itm=a: _ask_remove(app, itm))
        y += len(apps) * row_h

    y += S(22)
    return y