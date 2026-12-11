# -*- coding: utf-8 -*-
"""页面：备份与恢复

查看所有备份记录，支持按项或按分类一键还原系统设置。
数据与操作映射 core.backup：list_backups() / restore_entry() /
restore_category() / restore_all() / clear_backups() / manual_backup_all()
"""
import threading

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

MAX_ROWS = 60

_CAT_CN = {
    "cleaner": "垃圾清理", "performance": "性能优化", "startup": "启动项",
    "service": "服务管理", "network": "网络优化", "privacy": "隐私保护",
    "nvidia": "NVIDIA", "visual_effects": "视觉效果", "power_plan": "电源计划",
}
_TYPE_CN = {
    "registry": "注册表", "registry_tree": "注册表树", "service": "服务",
    "startup_item": "启动项", "cmd_output": "命令",
}

_state = {"items": [], "loaded": False, "busy": ""}


def _load(app):
    if _state["busy"]:
        return
    _state["busy"] = "load"
    app.request_redraw()

    def work():
        from core import backup as B
        try:
            _state["items"] = B.list_backups() or []
        except Exception as e:
            app.log(f"备份记录读取失败: {e}", "ERROR")
            _state["items"] = []
        _state["loaded"] = True
        _state["busy"] = ""
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于备份数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _load(app)
    else:
        app.request_redraw(0)


def _restore_one(app, entry):
    if _state["busy"]:
        return
    _state["busy"] = entry.get("key", "?")
    app.request_redraw()

    def work():
        from core import backup as B
        try:
            ok, msg = B.restore_entry(entry)
            app.log(f"恢复 · {entry.get('label', '?')}：{msg}",
                    "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"恢复 · {entry.get('label', '?')}：异常 {e}", "ERROR")
        _state["busy"] = ""
        _load(app)

    threading.Thread(target=work, daemon=True).start()


def _restore_all(app):
    if _state["busy"]:
        return

    def go():
        _state["busy"] = "all"
        app.request_redraw()

        def work():
            from core import backup as B
            try:
                ok, msg = B.restore_all()
                app.log(f"全部恢复：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"全部恢复：异常 {e}", "ERROR")
            _state["busy"] = ""
            _load(app)

        threading.Thread(target=work, daemon=True).start()

    app.dialog(
        "确认全部恢复",
        [("将按时间从新到旧还原全部备份，可能批量回退已做的优化/禁用设置。", T.WARN)],
        [("取消", "secondary", None),
         ("确认恢复", "danger", go)],
    )


def _manual_backup(app):
    """立即备份：对全部支持手动快照的分类采集当前状态（只读，不改动系统）"""
    if _state["busy"]:
        return
    _state["busy"] = "backup"
    app.request_redraw()

    def work():
        from core import backup as B
        try:
            ok, msg = B.manual_backup_all()
            app.log(f"手动备份：{msg}", "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"手动备份：异常 {e}", "ERROR")
        _state["busy"] = ""
        _load(app)

    threading.Thread(target=work, daemon=True).start()


def _clear(app):
    if _state["busy"]:
        return

    def go():
        _state["busy"] = "clear"

        def work():
            from core import backup as B
            ok, msg = B.clear_backups()
            app.log(f"备份记录：{msg}", "OK" if ok else "WARN")
            _state["busy"] = ""
            _load(app)

        threading.Thread(target=work, daemon=True).start()

    app.dialog(
        "确认清空记录",
        [("将删除全部备份记录，之后无法还原任何已做的改动，确定继续？", T.WARN)],
        [("取消", "secondary", None),
         ("确认清空", "danger", go)],
    )


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if not _state["loaded"] and not _state["busy"]:
        _load(app)

    items = _state["items"]
    cats = sorted({it.get("category", "?") for it in items})

    # ---------------- 统计条 ----------------
    stats = [(str(len(items)), "备份记录", True),
             (str(len(cats)), "涉及分类", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    bx = x + cw - S(18)
    pending = []
    for label, kind, cb in (("清空记录", "ghost", _clear),
                            ("全部恢复", "secondary", _restore_all),
                            ("立即备份", "primary", _manual_backup)):
        bw = C.btn_width(label, kind=kind)
        bx -= bw
        pending.append((bx, bw, label, kind, cb))
        bx -= S(9)
    for px, bw, label, kind, cb in pending:
        C.Btn(surf, px, y + (bar_h - S(29)) / 2, bw, S(29), label, kind=kind,
              on_click=lambda f=cb: f(app))
    y += bar_h + S(18)

    # ---------------- 记录表 ----------------
    C.section_title(surf, x, y, "备份记录",
                    right=f"禁用/优化前的系统状态，可按项还原" if items else "",
                    right_x=x + cw)
    y += S(32)

    if _state["busy"] == "load":
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        C.loading_dots(surf, x + S(24), y + S(46), sub="正在读取备份记录…")
        y += box_h + S(16)
    elif not items:
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        cv.create_text(x + cw / 2, y + box_h / 2,
                       text="暂无备份记录。执行禁用/优化操作时会自动创建，"
                            "也可点击右上角「立即备份」手动创建。",
                       fill=T.TEXT3, font=F.label)
        y += box_h + S(16)
    else:
        y += _table(surf, x, y, cw, items[-MAX_ROWS:][::-1], app)
        if len(items) > MAX_ROWS:
            cv.create_text(x, y + S(2),
                           text=f"仅显示最近 {MAX_ROWS} 条，共 {len(items)} 条。",
                           fill=T.TEXT3, font=F.caption, anchor="w")
            y += S(22)

    cv.create_text(x, y + S(8),
                   text="说明：恢复按备份时的原值写回；启动项恢复会写回注册表或启动目录。"
                        "「全部恢复」按时间从新到旧逐条还原。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(32)

    return y


def _table(surf, x, y, cw, items, app):
    cv = surf.cv
    F = T.fonts()

    col_op = S(70)
    col_time = S(150)
    col_type = S(84)
    col_cat = S(96)
    op_r = x + cw - S(12)
    time_r = op_r - col_op - S(6)
    type_r = time_r - col_time - S(6)
    cat_r = type_r - col_type - S(6)
    name_r = cat_r - col_cat - S(6)
    name_x = x + S(14)
    head_h = S(34)
    row_h = S(38)

    table_h = head_h + len(items) * row_h
    round_rect(cv, x, y, x + cw, y + table_h, T.R_CARD, fill=T.CARD,
               outline=T.LINE)
    cv.create_rectangle(x + 1, y + 1, x + cw - 1, y + head_h - 1, fill=T.SUNKEN)
    cv.create_line(x + 1, y + head_h, x + cw - 1, y + head_h, fill=T.LINE2)

    hy = y + head_h / 2
    cv.create_text(name_x, hy, text="名称", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(name_r, hy, text="", fill=T.TEXT3, font=F.table_head)
    cv.create_text(cat_r, hy, text="分类", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(type_r, hy, text="类型", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(time_r, hy, text="备份时间", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(op_r, hy, text="操作", fill=T.TEXT3,
                   font=F.table_head, anchor="e")

    for i, it in enumerate(items):
        ry = y + head_h + i * row_h
        if i:
            cv.create_line(x + 1, ry, x + cw - 1, ry, fill=T.LINE)
        cy = ry + row_h / 2
        label = it.get("label", it.get("key", "—"))

        cv.create_text(name_x, cy,
                       text=C._ellipsize(label, (F.ui_family, -T._s(11.5), "bold"),
                                         name_r - name_x - S(14)),
                       fill=T.TEXT,
                       font=(F.ui_family, -T._s(11.5), "bold"), anchor="w")
        cv.create_text(cat_r, cy,
                       text=_CAT_CN.get(it.get("category", ""),
                                        it.get("category", "—")),
                       fill=T.TEXT2, font=F.label, anchor="e")
        cv.create_text(type_r, cy,
                       text=_TYPE_CN.get(it.get("type", ""),
                                         it.get("type", "—")),
                       fill=T.TEXT2, font=F.label, anchor="e")
        cv.create_text(time_r, cy, text=it.get("timestamp", "—"),
                       fill=T.TEXT3, font=F.num, anchor="e")

        bw = C.btn_width("恢复", small=True)
        C.static_btn(surf, op_r - bw, cy - S(13), bw, S(25), "恢复",
                     kind="secondary", small=True,
                     on_click=lambda e=it: _restore_one(app, e))
    return table_h + S(16)
