# -*- coding: utf-8 -*-
"""页面：启动项管理

管理开机自启动项：每项独立开关（禁用前自动备份，可随时恢复）。
数据与操作映射 core.performance：
  list_all_startup() / disable_startup() / enable_startup_item() / disable_all_startup()
"""
import threading

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

_state = {"items": [], "loaded": False, "busy": ""}


def _load(app):
    if _state["busy"]:
        return
    _state["busy"] = "load"

    def work():
        from core import performance as P
        try:
            _state["items"] = P.list_all_startup() or []
        except Exception as e:
            app.log(f"启动项列表获取失败: {e}", "ERROR")
            _state["items"] = []
        _state["loaded"] = True
        _state["busy"] = ""
        app.log(f"启动项列表已刷新：共 {len(_state['items'])} 项", "INFO")
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于启动项数据到位"""
    if _state["busy"]:
        return
    if not _state["loaded"]:
        _load(app)
    else:
        app.request_redraw(0)


def _disable_one(app, name):
    if _state["busy"]:
        return
    _state["busy"] = name
    app.request_redraw()

    def work():
        from core import performance as P
        try:
            ok, msg = P.disable_startup(name)
            app.log(f"启动项 · {name}：{msg}", "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"启动项 · {name}：禁用异常 {e}", "ERROR")
        _state["busy"] = ""
        _load(app)

    threading.Thread(target=work, daemon=True).start()


def _enable_one(app, item):
    if _state["busy"]:
        return
    name = item.get("name", "")
    _state["busy"] = name
    app.request_redraw()

    def work():
        from core import performance as P
        try:
            ok, msg = P.enable_startup_item(name, item.get("command", ""),
                                            item.get("source", ""))
            app.log(f"启动项 · {name}：{msg}", "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"启动项 · {name}：启用异常 {e}", "ERROR")
        _state["busy"] = ""
        _load(app)

    threading.Thread(target=work, daemon=True).start()


def _disable_all(app):
    if _state["busy"]:
        return

    def go():
        _state["busy"] = "all"
        app.request_redraw()

        def work():
            from core import performance as P
            try:
                # core 返回 (成功数, 总数, 信息) 三元组
                ok_n, total, msg = P.disable_all_startup()
                app.log(f"启动项：{msg}（{ok_n}/{total} 成功）",
                        "OK" if ok_n == total else "WARN")
            except Exception as e:
                app.log(f"启动项批量禁用失败: {e}", "ERROR")
            _state["busy"] = ""
            _load(app)

        threading.Thread(target=work, daemon=True).start()

    app.dialog(
        "确认全部禁用",
        [("将禁用全部启动项，可能影响系统组件与安全软件开机自启。", T.WARN),
         ("每项禁用前都会自动备份，可在此页点「启用」恢复。", T.TEXT2)],
        [("取消", "secondary", None),
         ("确认禁用", "danger", go)],
    )


def _enable_all(app):
    if _state["busy"]:
        return
    _state["busy"] = "all"
    app.request_redraw()
    app.log("启动项：全部启用（从备份恢复）", "INFO")

    def work():
        from core import performance as P
        try:
            r = P.enable_all_startup()
            ok_n, total, msg = (r if isinstance(r, tuple) and len(r) == 3
                                else (0, 0, str(r)))
            app.log(f"全部启用完成：{msg}", "OK" if ok_n else "WARN")
        except Exception as e:
            app.log(f"全部启用：异常 {e}", "ERROR")
        _state["busy"] = ""
        _load(app)

    threading.Thread(target=work, daemon=True).start()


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
    n_on = sum(1 for it in items if it.get("enabled"))
    n_off = len(items) - n_on

    # ---------------- 统计条 ----------------
    stats = [(str(len(items)), "启动项总数", True),
             (str(n_on), "已启用", False),
             (str(n_off), "已禁用", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    bx = x + cw - S(18)
    pending = []

    for label, kind, cb in (("全部启用", "secondary", _enable_all),
                            ("全部禁用", "danger", _disable_all),
                            ("刷新", "secondary", _load)):
        bw = C.btn_width(label)
        bx -= bw
        pending.append((bx, bw, label, kind, cb))
        bx -= S(9)
    for px, bw, label, kind, cb in pending:
        C.Btn(surf, px, y + (bar_h - S(29)) / 2, bw, S(29), label, kind=kind,
              on_click=lambda f=cb: f(app))
    y += bar_h + S(18)

    # ---------------- 列表 ----------------
    right = "禁用前自动备份，可随时在此恢复" if items else ""
    C.section_title(surf, x, y, "启动项列表", right=right, right_x=x + cw)
    y += S(32)

    if _state["busy"] == "load":
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        C.loading_dots(surf, x + S(24), y + S(46), sub="正在读取启动项…")
        y += box_h + S(16)
    elif not items:
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        cv.create_text(x + cw / 2, y + box_h / 2, text="未发现任何启动项。",
                       fill=T.TEXT3, font=F.label)
        y += box_h + S(16)
    else:
        y += _table(surf, x, y, cw, items, app)

    cv.create_text(x, y + S(8),
                   text="说明：禁用启动项会先备份再移除；恢复时按来源写回注册表或启动目录。"
                        "系统项（如 OneDrive、输入法）建议保留。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(32)

    return y


def _table(surf, x, y, cw, items, app):
    """状态 / 名称 / 命令 / 来源 / 操作 表格，返回总高"""
    cv = surf.cv
    F = T.fonts()

    col_op = S(70)
    col_src = S(96)
    col_st = S(78)
    # 从右往左：操作 | 来源 | 状态 | 命令 | 名称
    op_r = x + cw - S(12)
    src_r = op_r - col_op - S(6)
    st_r = src_r - col_src - S(6)
    cmd_r = st_r - col_st - S(6)
    name_x = x + S(14)
    head_h = S(34)
    row_h = S(38)

    table_h = head_h + len(items) * row_h
    round_rect(cv, x, y, x + cw, y + table_h, T.R_CARD, fill=T.CARD,
               outline=T.LINE)
    cv.create_rectangle(x + 1, y + 1, x + cw - 1, y + head_h - 1, fill=T.SUNKEN)
    cv.create_line(x + 1, y + head_h, x + cw - 1, y + head_h, fill=T.LINE2)

    hy = y + head_h / 2
    cv.create_text(name_x, hy, text="启动项", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(cmd_r, hy, text="命令", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(st_r, hy, text="状态", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(src_r, hy, text="来源", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(op_r, hy, text="操作", fill=T.TEXT3,
                   font=F.table_head, anchor="e")

    for i, it in enumerate(items):
        ry = y + head_h + i * row_h
        if i:
            cv.create_line(x + 1, ry, x + cw - 1, ry, fill=T.LINE)
        cy = ry + row_h / 2
        on = bool(it.get("enabled"))
        name = it.get("display_name") or it.get("name", "—")
        cmd = it.get("command", "") or "—"

        cv.create_text(name_x, cy,
                       text=C._ellipsize(name, (F.ui_family, -T._s(11.5), "bold"),
                                         S(190)),
                       fill=T.TEXT,
                       font=(F.ui_family, -T._s(11.5), "bold"), anchor="w")
        cv.create_text(cmd_r, cy,
                       text=C._ellipsize(cmd, F.label,
                                         cmd_r - name_x - S(204)),
                       fill=T.TEXT2, font=F.label, anchor="e")
        # 状态胶囊
        if on:
            C.result_tag(surf, st_r, cy, "已启用", anchor="e", level=0)
        else:
            C.result_tag(surf, st_r, cy, "已禁用", anchor="e", level=3)
        cv.create_text(src_r, cy, text=it.get("source", "—")[:10],
                       fill=T.TEXT2, font=F.label, anchor="e")

        bw = C.btn_width("启用" if not on else "禁用", small=True)
        bx = x + cw - S(12) - bw
        label = "启用" if not on else "禁用"
        C.static_btn(surf, bx, cy - S(13), bw, S(25), label,
                     kind="ghost" if not on else "secondary", small=True,
                     on_click=lambda it=it, on=on:
                     _enable_one(app, it) if not on else _disable_one(app, it["name"]))
    return table_h + S(16)
