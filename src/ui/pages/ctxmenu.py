# -*- coding: utf-8 -*-
"""页面：右键菜单管理

列出 Windows 资源管理器右键菜单项（Shell 扩展），逐个禁用/启用。
改动写入注册表 LegacyDisable 值，可逆；操作前二次确认。
"""
import threading

from ui import components as C
from ui import theme as T

S = T.S
PAD = T.PAD_PAGE

_state = {"items": [], "busy": False, "loaded": False}


def _refresh(app):
    _state["busy"] = True
    app.request_redraw()

    def work():
        from core import ctxmenu as CM
        try:
            items = CM.list_handlers()
            _state["items"] = items
            _state["loaded"] = True
            app.log(f"右键菜单项已刷新：共 {len(items)} 项", "INFO")
        except Exception as e:
            app.log(f"右键菜单列表获取失败: {e}", "ERROR")
            _state["items"] = []
        _state["busy"] = False
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于菜单数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _refresh(app)
    else:
        app.request_redraw(0)


def _ask_toggle(app, item):
    action = "禁用" if not item["disabled"] else "启用"
    app.dialog(
        f"{action}菜单项",
        [f"确定要{action}该右键菜单项吗？",
         (item.get("display") or item["name"], T.TEXT),
         (item["clsid"] or "(无 CLSID)", T.TEXT3),
         ("修改注册表，重启资源管理器后生效", T.TEXT3)],
        [("取消", "secondary", None),
         (action, "danger" if action == "禁用" else "primary",
          lambda: _do_toggle(app, item))],
    )


def _do_toggle(app, item):
    def work():
        from core import ctxmenu as CM
        target = not item["disabled"]
        try:
            ok, msg = CM.set_disabled(item["loc"], item["name"], target)
            if ok:
                item["disabled"] = target
            app.log(f"{item['name']}：{msg}", "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"{item['name']}：操作异常 {e}", "ERROR")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def _restart_explorer(app):
    """一键重启资源管理器使菜单更改生效（二次确认，桌面闪黑数秒）"""
    def go():
        def work():
            from core import ctxmenu as CM
            try:
                ok, msg = CM.restart_explorer()
                app.log(f"右键菜单：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"右键菜单：重启资源管理器异常 {e}", "ERROR")
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    app.dialog(
        "重启资源管理器",
        [("桌面与任务栏会闪黑数秒后自动恢复，未保存的"
          "资源管理器窗口位置会丢失。", T.WARN),
         ("右键菜单的启用/禁用更改将在重启后立即生效。", T.TEXT2)],
        [("取消", "secondary", None),
         ("立即重启", "primary", go)],
    )


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if not _state["loaded"] and not _state["busy"]:
        _refresh(app)

    items = _state["items"]
    disabled_n = sum(1 for it in items if it["disabled"])
    loc_n = len(set(it["loc"] for it in items))

    stats = [(str(len(items)), "菜单项", True),
             (str(disabled_n), "已禁用", False),
             (f"{loc_n} 类", "位置", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    # ---------------- 标题 + 刷新 ----------------
    C.section_title(surf, x, y, "右键菜单项")
    refresh_w = S(116)
    restart_w = S(146)
    C.static_btn(surf, x + cw - S(16) - restart_w - S(9) - refresh_w,
                 y - S(6), restart_w, S(30),
                 "重启资源管理器", "secondary", small=True,
                 on_click=lambda: _restart_explorer(app))
    C.static_btn(surf, x + cw - S(16) - refresh_w, y - S(6), refresh_w, S(30),
                 "刷新中…" if _state["busy"] else "刷新列表", "primary", small=True,
                 on_click=lambda: _refresh(app))
    y += S(38)

    # ---------------- 表头 ----------------
    head_h = S(28)
    col_name = cw - S(320)
    cv.create_text(x, y, text="名称", fill=T.TEXT3, font=F.table_head,
                   anchor="w")
    cv.create_text(x + col_name, y, text="位置", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(x + col_name + S(140), y, text="状态", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    y += head_h

    row_h = S(36)
    if _state["busy"]:
        C.loading_dots(surf, x + S(4), y + S(16), sub="正在读取右键菜单项…")
        y += S(70)
    elif not items:
        cv.create_text(x + S(4), y + S(24), text="未发现菜单项",
                       fill=T.TEXT3, font=F.note, anchor="w")
        y += S(70)
    else:
        for i, it in enumerate(items):
            ry = y + i * row_h
            if i:
                cv.create_line(x, ry, x + cw, ry, fill=T.LINE)
            name = C._ellipsize(it.get("display") or it["name"], F.table,
                                col_name - S(12))
            cv.create_text(x + S(4), ry + row_h / 2, text=name, fill=T.TEXT,
                           font=F.table, anchor="w")
            cv.create_text(x + col_name, ry + row_h / 2, text=it["loc"],
                           fill=T.TEXT2, font=F.caption, anchor="w")
            stxt = "已禁用" if it["disabled"] else "已启用"
            sc = T.DANGER if it["disabled"] else T.OK
            cv.create_text(x + col_name + S(140), ry + row_h / 2, text=stxt,
                           fill=sc, font=F.caption, anchor="w")
            label = "启用" if it["disabled"] else "禁用"
            kind = "ghost" if it["disabled"] else "danger"
            C.static_btn(surf, x + cw - S(72), ry + S(5), S(64), S(26),
                         label, kind, small=True,
                         on_click=lambda itm=it: _ask_toggle(app, itm))
        y += len(items) * row_h

    y += S(22)
    return y