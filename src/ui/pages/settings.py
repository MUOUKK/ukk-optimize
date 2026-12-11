# -*- coding: utf-8 -*-
"""页面：设置

关于信息、开机自启、桌面悬浮监控窗、定时自动清理、检查更新。
"""
from ui import components as C
from ui import render as R
from ui import theme as T
from ui.draw import app_icon_image
import ui.floatwin as floatwin

S = T.S
_s = T._s
PAD = T.PAD_PAGE

VERSION = "v5.0"

# 悬浮窗显示分组（与 floatwin._CONFIG 键一致）
FW_ITEMS = [("cpu", "CPU"), ("gpu", "GPU"), ("mem", "内存"), ("sys", "系统")]

_state = {"autostart": None, "floatwin": False, "sched": None,
          "loaded": False, "fw_items": {}}


def _ensure_loaded():
    if _state["loaded"]:
        return
    _state["loaded"] = True
    try:
        from core import autostart
        _state["autostart"] = autostart.is_enabled()
    except Exception:
        _state["autostart"] = False
    try:
        from core import schedule
        _state["sched"] = schedule.is_enabled()
    except Exception:
        _state["sched"] = False
    _state["floatwin"] = floatwin.is_running()
    _state["fw_items"] = floatwin.get_items()


def _toggle_perf(app, on):
    R.set_perf(bool(on), manual=True)
    app.log(f"性能渲染模式：{'已开启' if on else '已关闭（自动）'}", "OK", src="设置")
    app.request_redraw(0)


def _toggle_fw_item(app, key, on):
    floatwin.set_item(key, on)
    _state["fw_items"][key] = on
    lbl = dict(FW_ITEMS)[key]
    app.log(f"悬浮窗显示项 {lbl}：{'显示' if on else '隐藏'}", "OK", src="设置")


def _toggle_autostart(app, on):
    from core import autostart
    ok, msg = autostart.set_enabled(bool(on))
    if ok:
        _state["autostart"] = bool(on)
    app.log(f"开机自启：{msg}", "OK" if ok else "WARN", src="设置")
    app.request_redraw()


def _toggle_floatwin(app, on):
    if on:
        floatwin.start(app, on_close=lambda: _on_floatwin_closed(app))
        _state["floatwin"] = True
        app.log("桌面悬浮监控窗：已开启", "OK", src="设置")
    else:
        floatwin.stop()
        _state["floatwin"] = False
        app.log("桌面悬浮监控窗：已关闭", "OK", src="设置")
    app.request_redraw()


def _on_floatwin_closed(app):
    _state["floatwin"] = False
    app.log("桌面悬浮监控窗：已关闭", "OK", src="设置")
    app.request_redraw()


def _toggle_sched(app, on):
    from core import schedule
    ok, msg = schedule.set_enabled(bool(on))
    if ok:
        _state["sched"] = bool(on)
    app.log(f"定时清理：{msg}", "OK" if ok else "WARN", src="设置")
    app.request_redraw()


def _check_update(app):
    app.dialog(
        "检查更新",
        [(f"当前版本 {VERSION}，已是最新版本。", T.TEXT2)],
        [("确定", "primary", None)],
    )


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    _ensure_loaded()

    # ---------------- 关于 ----------------
    C.section_title(surf, x, y, "关于")
    y += S(32)
    about_h = S(140)
    C.card(surf, x, y, cw, about_h)

    # 品牌 logo + 名称/版本
    _logo = app_icon_image(_s(34))
    if _logo is not None:
        cv.create_image(x + S(37), y + S(43), image=_logo, anchor="center")
    cv.create_text(x + S(70), y + S(32), text=f"UKK 优化  {VERSION}",
                   fill=T.TEXT, font=F.card_title, anchor="w")
    cv.create_text(x + S(70), y + S(58),
                   text="Windows 系统优化工具 · 深色科技风自绘界面",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    cv.create_text(x + S(70), y + S(80),
                   text="12 个优化模块 · 后台采集 · 操作前备份可恢复",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    cv.create_text(x + S(70), y + S(102),
                   text="作者：发仔", fill=T.TEXT3,
                   font=F.caption, anchor="w")
    cv.create_text(x + cw - S(20), y + about_h - S(20),
                   text="UKK 优化 · 保留所有权利", fill=T.TEXT3,
                   font=F.note, anchor="e")

    # 检查更新按钮（右上）
    bw = C.btn_width("检查更新", small=True)
    C.Btn(surf, x + cw - S(20) - bw, y + S(20), bw, S(29), "检查更新",
          kind="secondary", small=True, on_click=lambda: _check_update(app))
    y += about_h + S(18)

    # ---------------- 通用设置 ----------------
    C.section_title(surf, x, y, "通用设置")
    y += S(32)
    set_h = S(270)
    C.card(surf, x, y, cw, set_h)

    # 开机自启
    py = y + S(20)
    C.Checkbox(surf, x + S(20), py, on=bool(_state["autostart"]),
               on_toggle=lambda on: _toggle_autostart(app, on))
    cv.create_text(x + S(48), py + S(7), text="开机自启", fill=T.TEXT,
                   font=F.label, anchor="w")
    cv.create_text(x + S(48), py + S(32),
                   text="开启后 UKK 优化随 Windows 启动（写入当前用户注册表 Run 键）",
                   fill=T.TEXT3, font=F.caption, anchor="w")

    # 桌面悬浮监控窗
    py = y + S(84)
    C.Checkbox(surf, x + S(20), py, on=bool(_state["floatwin"]),
               on_toggle=lambda on: _toggle_floatwin(app, on))
    cv.create_text(x + S(48), py + S(7), text="桌面悬浮监控窗", fill=T.TEXT,
                   font=F.label, anchor="w")
    cv.create_text(x + S(48), py + S(32),
                   text="常驻置顶小窗实时显示 CPU / GPU / 内存占用（可拖动）",
                   fill=T.TEXT3, font=F.caption, anchor="w")

    # 悬浮窗显示项
    py = y + S(150)
    xt = x + S(20)
    for key, lbl in FW_ITEMS:
        C.Checkbox(surf, xt, py, on=bool(_state["fw_items"].get(key, True)),
                   on_toggle=lambda on, k=key: _toggle_fw_item(app, k, on))
        cv.create_text(xt + S(27), py + S(7), text=lbl, fill=T.TEXT,
                       font=F.label, anchor="w")
        xt += S(104)

    # 渲染模式（低配/虚拟机上卡顿时可手动切换）
    py = y + S(210)
    C.Checkbox(surf, x + S(20), py, on=bool(R.PERF),
               on_toggle=lambda on: _toggle_perf(app, on))
    cv.create_text(x + S(48), py + S(7), text="性能渲染模式", fill=T.TEXT,
                   font=F.label, anchor="w")
    cv.create_text(x + S(48), py + S(32),
                   text="渲染耗时较高时自动启用；手动开启后画质略降、运行更流畅",
                   fill=T.TEXT3, font=F.caption, anchor="w")

    y += set_h + S(18)

    # ---------------- 定时清理 ----------------
    C.section_title(surf, x, y, "定时清理")
    y += S(32)
    sched_h = S(92)
    C.card(surf, x, y, cw, sched_h)

    py = y + S(24)
    C.Checkbox(surf, x + S(20), py, on=bool(_state["sched"]),
               on_toggle=lambda on: _toggle_sched(app, on))
    cv.create_text(x + S(48), py + S(7), text="定时自动清理", fill=T.TEXT,
                   font=F.label, anchor="w")
    cv.create_text(x + S(48), py + S(32),
                   text="每天 02:00 自动清理垃圾文件（写入 Windows 计划任务）",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    y += sched_h + S(18)

    return y