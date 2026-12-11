# -*- coding: utf-8 -*-
"""页面：隐私保护

遥测、广告追踪、Cortana、活动历史、位置、应用权限与历史记录清理。
操作全部映射 core.privacy 的对应函数（27 项）。
"""
import threading

from ui import components as C
from ui import theme as T

S = T.S
PAD = T.PAD_PAGE

CATS = ["全部", "遥测与广告", "搜索与语音", "历史与位置", "权限与同步", "清理记录"]

# (key, 名称, 分类, 风险, 描述, [(按钮, core函数名)...])
OPT = [
    ("telemetry", "Windows 遥测", "遥测与广告", 1,
     "停用 DiagTrack 等诊断数据服务与计划任务。恢复不完整：部分值会写成非原值。",
     [("禁用", "disable_telemetry"), ("恢复", "restore_telemetry")]),
    ("error_report", "错误报告", "遥测与广告", 1,
     "关闭 Windows 错误报告（WER）。应用崩溃信息不再上传微软。",
     [("禁用", "disable_error_reporting")]),
    ("ceip", "客户体验改善计划", "遥测与广告", 1,
     "停用 CEIP 计划任务（兼容性遥测）。不影响系统功能。",
     [("禁用", "disable_customer_experience")]),
    ("input_personal", "输入个性化", "遥测与广告", 1,
     "关闭触摸键盘/手写个性化（Inking 数据上传）。",
     [("禁用", "disable_input_personalization")]),
    ("ad_id", "广告 ID", "遥测与广告", 0,
     "重置并禁用应用广告标识符。应用内广告不再个性化。",
     [("禁用", "disable_ad_id")]),
    ("tailored", "定制体验", "遥测与广告", 0,
     "关闭「使用广告 ID 获得定制体验」相关设置项。",
     [("禁用", "disable_tailored_experiences")]),
    ("suggested", "推送广告与建议", "遥测与广告", 0,
     "关闭开始菜单/锁屏/设置页的建议与推广内容。不影响应用通知。",
     [("禁用", "disable_suggested_content")]),

    ("cortana", "Cortana 小娜", "搜索与语音", 1,
     "禁用 Cortana 与语音助手。搜索框仍可用（仅本地）。",
     [("禁用", "disable_cortana"), ("恢复", "restore_cortana")]),
    ("web_search", "开始菜单联网搜索", "搜索与语音", 1,
     "关闭开始菜单的 Bing 联网搜索，仅显示本地结果。",
     [("禁用", "disable_web_search"), ("恢复", "restore_web_search")]),
    ("highlights", "搜索亮点", "搜索与语音", 0,
     "关闭搜索框的「亮点」推荐内容（节假日、热点等）。",
     [("禁用", "disable_search_highlights")]),

    ("activity", "活动历史记录", "历史与位置", 1,
     "关闭时间线活动上传并清除本地活动历史。",
     [("禁用", "disable_activity_history"), ("恢复", "restore_activity_history")]),
    ("location", "位置服务", "历史与位置", 1,
     "关闭系统定位。地图/天气等应用需手动设置城市。",
     [("禁用", "disable_location"), ("恢复", "restore_location")]),
    ("sensors", "传感器", "历史与位置", 0,
     "关闭运动/方向传感器数据采集。台式机无影响。",
     [("禁用", "disable_sensors")]),

    ("app_access", "应用权限", "权限与同步", 1,
     "关闭应用对账户信息的访问（聊天、通话、邮件等权限）。",
     [("禁用", "disable_app_access")]),
    ("wifi_sense", "Wi-Fi 感知", "权限与同步", 1,
     "关闭热点自动连接与联系人网络共享（微软已逐步弃用）。",
     [("禁用", "disable_wifi_sense")]),
    ("cross_device", "跨设备体验", "权限与同步", 0,
     "关闭「在此设备上继续未完成的工作」等跨设备功能。",
     [("禁用", "disable_cross_device")]),
    ("find_device", "查找我的设备", "权限与同步", 0,
     "关闭设备位置上报。设备丢失后将无法远程定位。",
     [("禁用", "disable_find_my_device")]),
    ("push_install", "应用自动安装", "权限与同步", 0,
     "关闭「应用重新安装」——重置后自动恢复预装应用的功能。",
     [("禁用", "disable_push_install")]),
    ("remote", "远程协助", "权限与同步", 1,
     "关闭远程协助（RAS）。远程桌面（RDP）不受影响。",
     [("禁用", "disable_remote_assistance")]),
    ("cloud_sync", "云内容同步", "权限与同步", 1,
     "关闭设置同步与剪贴板跨设备云同步。",
     [("禁用", "disable_cloud_sync"), ("恢复", "restore_cloud_sync")]),
    ("smart_screen", "SmartScreen 联网检查", "权限与同步", 2,
     "关闭应用/文件信誉联网校验。未知程序不再被拦截，安全风险上升。",
     [("禁用", "disable_smart_screen_online")]),

    ("recent_docs", "最近使用记录", "清理记录", 0,
     "清除「最近的文件」跳转列表与快速访问记录。",
     [("立即清理", "clear_recent_docs")]),
    ("run_history", "运行对话框历史", "清理记录", 0,
     "清除 Win+R 运行框的下拉历史记录。",
     [("立即清理", "clear_run_history")]),
    ("clipboard", "剪贴板历史", "清理记录", 0,
     "清除云剪贴板保存的内容（Win+V 历史）。",
     [("立即清理", "clear_clipboard_history")]),
    ("ps_history", "PowerShell 历史", "清理记录", 0,
     "清除 PowerShell 命令历史文件（ConsoleHost_history.txt）。",
     [("立即清理", "clear_powershell_history")]),
    ("event_logs", "事件日志", "清理记录", 1,
     "清空系统/应用程序事件日志。故障排查依据将被删除。",
     [("立即清理", "clear_event_logs")]),
]

_state = {"flt": 0, "busy": "", "sel": {}}


def _sel_actions(key, labels):
    """成对按钮当前项着色：当前项 select（青底亮字），其余 ghost（同性能页）"""
    sel = _state["sel"]
    if key not in sel and labels:
        sel[key] = labels[0]
    cur = sel.get(key)
    return [(lb, "select" if lb == cur else "ghost") for lb in labels]


def _do_action(app, key, label, fn):
    """实际执行单个动作（后台线程）"""
    name = next((o[1] for o in OPT if o[0] == key), key)
    _state["busy"] = key
    app.request_redraw()
    app.log(f"隐私保护 · {name}：{label}", "INFO")

    def work():
        try:
            r = fn()
            ok, msg = (r if isinstance(r, tuple) and len(r) == 2
                       else (True, str(r)))
            app.log(f"隐私保护 · {name}：{msg}", "OK" if ok else "WARN")
        except Exception as e:
            app.log(f"隐私保护 · {name}：执行异常 {e}", "ERROR")
        _state["busy"] = ""
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def _run_action(app, key, label, fn_name):
    from core import privacy as P
    _state["sel"][key] = label
    fn = getattr(P, fn_name, None)
    name = next((o[1] for o in OPT if o[0] == key), key)
    if fn is None:
        app.log(f"隐私保护 · {name}：暂不支持「{label}」", "WARN")
        return
    if _state["busy"]:
        app.log(f"隐私保护：{_state['busy']} 正在执行，请稍候", "WARN")
        return

    risk = next((o[3] for o in OPT if o[0] == key), 0)
    if risk >= 2:
        app.dialog(
            f"确认执行 · {name}",
            [("该操作风险较高，可能降低系统安全防护，确定继续？", T.WARN)],
            [("取消", "secondary", None),
             ("确认执行", "danger", lambda: _do_action(app, key, label, fn))],
        )
    elif label == "立即清理":
        app.dialog(
            f"确认清理 · {name}",
            [("该操作会清除历史记录且无法恢复，确定继续？", T.WARN)],
            [("取消", "secondary", None),
             ("确认清理", "danger", lambda: _do_action(app, key, label, fn))],
        )
    else:
        _do_action(app, key, label, fn)


def _filtered():
    if _state["flt"] == 0:
        return OPT
    return [o for o in OPT if o[2] == CATS[_state["flt"]]]


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    # ---------------- 分类标签 ----------------
    th = C.tabs(surf, x, y, CATS, active=_state["flt"],
                on_pick=lambda i: (_state.update(flt=i),
                                   app.request_redraw()))
    y += th + S(16)

    # ---------------- 统计条 ----------------
    shown = _filtered()
    stats = [(str(len(OPT)), "项隐私设置", True),
             (str(len(shown)), "当前分类项数", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    bx = x + cw - S(18)
    bw = C.btn_width("一键隐私保护")
    bx -= bw
    C.Btn(surf, bx, y + (bar_h - S(29)) / 2, bw, S(29), "一键隐私保护",
          kind="primary",
          on_click=lambda: _bulk(app, [o for o in OPT if o[3] <= 1 and o[5][0][0] == "禁用"]))
    y += bar_h + S(18)

    # ---------------- 卡片（g3） ----------------
    cols = 3
    card_w = (cw - T.GAP * (cols - 1)) / cols
    card_h = S(118)
    for i, (key, name, cat, risk, desc, acts) in enumerate(shown):
        r, c = divmod(i, cols)
        cx = x + c * (card_w + T.GAP)
        cy = y + r * (card_h + T.GAP)
        C.opt_card(surf, cx, cy, card_w, card_h, name, desc, risk=risk,
                   actions=_sel_actions(key, [lb for lb, _fn in acts]),
                   key=key,
                   on_action=lambda k, lb: _run_action(
                       app, k, lb, next(fn for l2, fn in
                                        next(a for kk, *_r, a in OPT if kk == k)
                                        if l2 == lb)))
    rows_n = (len(shown) + cols - 1) // cols
    y += rows_n * card_h + max(0, rows_n - 1) * T.GAP + S(16)

    cv.create_text(x, y + S(6),
                   text="说明：「清理记录」类为一次性动作；其余项的开关可在对应分类单独恢复。"
                        "执行前会自动快照可恢复项。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y


def _bulk(app, items):
    if _state["busy"]:
        app.log(f"隐私保护：{_state['busy']} 正在执行，请稍候", "WARN")
        return

    def go():
        _state["busy"] = "bulk"
        app.request_redraw()
        app.log(f"一键隐私保护：开始执行 {len(items)} 项（低/无风险项）", "INFO")

        def work():
            from core import privacy as P
            done = 0
            for key, name, _cat, _risk, _desc, acts in items:
                fn_name = acts[0][1]
                fn = getattr(P, fn_name, None)
                if fn is None:
                    continue
                try:
                    r = fn()
                    ok, msg = (r if isinstance(r, tuple) and len(r) == 2
                               else (True, str(r)))
                    done += 1 if ok else 0
                    app.log(f"一键隐私 · {name}：{msg}", "OK" if ok else "WARN")
                except Exception as e:
                    app.log(f"一键隐私 · {name}：异常 {e}", "ERROR")
            _state["busy"] = ""
            app.log(f"一键隐私保护完成：成功 {done} / {len(items)}", "OK")
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    app.dialog(
        "确认一键隐私保护",
        [("将批量禁用多项隐私设置，改动自动备份，可到对应分类单独恢复。", T.WARN)],
        [("取消", "secondary", None),
         ("确认执行", "danger", go)],
    )
