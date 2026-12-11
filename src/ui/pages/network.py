# -*- coding: utf-8 -*-
"""页面：网络优化

TCP/IP 参数、DNS、QoS、IPv6、网络重置与诊断。
数据与操作映射 core.network；分组卡片（g3）+ 快捷操作 + 诊断。
"""
import threading

from core import network as N
from ui import components as C
from ui import theme as T

S = T.S
PAD = T.PAD_PAGE

_state = {"adapter": None, "loaded": False, "busy": "", "sel": {}}


def _sel_actions(key, labels):
    """成对按钮当前项着色：当前项 select（青底亮字），其余 ghost（同性能页）"""
    sel = _state["sel"]
    if key not in sel and labels:
        sel[key] = labels[0]
    cur = sel.get(key)
    return [(lb, "select" if lb == cur else "ghost") for lb in labels]


def _run_click(key, label, acts):
    """记录当前项并执行对应动作（acts: [(label, fn), ...]）"""
    _state["sel"][key] = label
    dict((l, f) for l, f in acts)[label]()


def _run(app, name, fn, risk=0):
    """通用后台执行器：fn() -> (ok, msg)；risk>=2 先弹二次确认"""
    def go():
        if _state["busy"]:
            app.log(f"网络优化：{_state['busy']} 正在执行，请稍候", "WARN")
            return
        _state["busy"] = name
        app.request_redraw()
        app.log(f"网络优化 · {name}：开始执行", "INFO")

        def work():
            try:
                r = fn()
                ok, msg = (r if isinstance(r, tuple) and len(r) == 2
                           else (True, str(r)))
                app.log(f"网络优化 · {name}：{msg}", "OK" if ok else "WARN")
            except Exception as e:
                app.log(f"网络优化 · {name}：执行异常 {e}", "ERROR")
            _state["busy"] = ""
            app.request_redraw()

        threading.Thread(target=work, daemon=True).start()

    if risk >= 2:
        app.dialog(
            f"确认执行 · {name}",
            [("该操作会重置网络相关配置，可能需重启电脑或导致网络短暂中断，确定继续？", T.WARN)],
            [("取消", "secondary", None),
             ("确认执行", "danger", go)],
        )
    else:
        go()


def _load_adapter(app):
    if _state["busy"]:
        return
    _state["busy"] = "loading"

    def work():
        from core import sysinfo as SI
        try:
            adapters = SI.get_network_info() or []
            _state["adapter"] = adapters[0] if adapters else None
        except Exception as e:
            app.log(f"网卡信息读取失败: {e}", "ERROR")
            _state["adapter"] = None
        _state["loaded"] = True
        _state["busy"] = ""
        app.request_redraw()

    threading.Thread(target=work, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时，若网卡数据缺失则重试加载"""
    if _state["adapter"] is None and not _state["busy"]:
        _load_adapter(app)
    else:
        app.request_redraw(0)


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    if _state["adapter"] is None and not _state["busy"]:
        _load_adapter(app)
    ad = _state["adapter"]
    ad_name = (ad or {}).get("description") if isinstance(ad, dict) else None

    # ---------------- 网卡信息 ----------------
    info = ad if isinstance(ad, dict) else {}
    top_h = S(96)
    C.card(surf, x, y, cw, top_h)
    px, py = x + S(16), y + S(14)
    cv.create_text(px, py + S(9), text=ad_name or "正在读取活动网卡…",
                   fill=T.TEXT, font=F.card_title, anchor="w")
    rows = [
        ("IP 地址", info.get("ip") or "—"),
        ("默认网关", info.get("gateway") or "—"),
        ("DNS", info.get("dns") or "—"),
        ("MAC", info.get("mac") or "—"),
    ]
    half = (cw - S(32)) / 2
    for i, (k, v) in enumerate(rows):
        r, c = divmod(i, 2)
        kx = px + c * half
        cv.create_text(kx, py + S(40) + r * S(24), text=k, fill=T.TEXT3,
                       font=F.label, anchor="w")
        cv.create_text(kx + S(72), py + S(40) + r * S(24), text=v,
                       fill=T.TEXT2, font=F.num, anchor="w")
    y += top_h + S(18)

    # ---------------- TCP / 参数优化（g3 卡片） ----------------
    C.section_title(surf, x, y, "参数优化", right="改动写入注册表，可在此恢复",
                    right_x=x + cw)
    y += S(32)
    groups = [
        [("TCP 优化", "优化 TCP 全局参数（拥塞控制、自动调优）。"
          "网络应用需重启后完全生效。", 1,
          [("执行 TCP 优化", lambda: _run(app, "TCP 优化", N.optimize_tcp)),
           ("高级优化", lambda: _run(app, "高级 TCP 优化", N.optimize_tcp_advanced)),
           ("恢复默认", lambda: _run(app, "恢复 TCP", N.restore_tcp_advanced))]),
         ("MTU 优化", "探测并设置最优 MTU 值，减少分包。"
          "VPN/PPPoE 环境下效果明显。", 0,
          [("自动探测 MTU", lambda: _run(app, "MTU 优化", N.optimize_mtu))]),
         ("QoS 保留带宽", "把多媒体调度保留从 20% 关到 0，"
          "后台音视频在重负载下可能卡顿。", 1,
          [("释放保留带宽", lambda: _run(app, "QoS 带宽", N.set_qos_bandwidth))]),
         ("禁用 IPv6", "仅使用 IPv4。纯 IPv4 环境可略微减少地址协商耗时。", 1,
          [("禁用 IPv6", lambda: _run(app, "禁用 IPv6", N.disable_ipv6)),
           ("恢复 IPv6", lambda: _run(app, "启用 IPv6", N.enable_ipv6))]),
         ("关闭代理", "清除系统代理与自动检测（PAC）。"
          "使用代理上网的软件会失去代理。", 1,
          [("关闭系统代理", lambda: _run(app, "关闭代理", N.disable_proxy))]),
         ("网卡节能", "关闭网卡节能选项（LSO / RDC），降低延迟。"
          "待机功耗略微上升。", 1,
          [("关闭 LSO", lambda: _run(app, "LSO", N.set_lso)),
           ("关闭 RDC", lambda: _run(app, "RDC", N.set_rdc))]),
         ("网络发现", "控制是否在网络中可见。公共网络建议关闭。", 1,
          [("开启", lambda: _run(app, "网络发现", lambda: N.set_network_discovery(True))),
           ("关闭", lambda: _run(app, "网络发现", lambda: N.set_network_discovery(False)))]),
         ("文件共享", "SMB 文件共享开关。不需要共享时建议关闭。", 1,
          [("开启", lambda: _run(app, "文件共享", lambda: N.set_file_sharing(True))),
           ("关闭", lambda: _run(app, "文件共享", lambda: N.set_file_sharing(False)))])],
    ][0]
    cols = 3
    card_w = (cw - T.GAP * (cols - 1)) / cols
    card_h = S(118)
    for i, (name, desc, risk, acts) in enumerate(groups):
        r, c = divmod(i, cols)
        cx = x + c * (card_w + T.GAP)
        cy = y + r * (card_h + T.GAP)
        C.opt_card(surf, cx, cy, card_w, card_h, name, desc, risk=risk,
                   actions=_sel_actions(name, [lb for lb, _ in acts]),
                   key=name,
                   on_action=lambda k, lb, a=acts: _run_click(k, lb, a))
    rows_n = (len(groups) + cols - 1) // cols
    y += rows_n * card_h + max(0, rows_n - 1) * T.GAP + S(18)

    # ---------------- DNS 与诊断 ----------------
    C.section_title(surf, x, y, "DNS 与诊断", right=None, right_x=x + cw)
    y += S(32)
    dns_h = S(96)
    C.card(surf, x, y, cw, dns_h)
    cv.create_text(x + S(16), y + S(24), text="DNS 设置", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    cv.create_text(x + S(16), y + S(52),
                   text="切换公共 DNS 可改善解析速度；恢复自动（DHCP）由路由器分配。",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    bx = x + cw - S(16)
    for label, cb in (("阿里 DNS", lambda: _run(app, "DNS", lambda: N.set_dns("223.5.5.5", "223.6.6.6"))),
                      ("114 DNS", lambda: _run(app, "DNS", lambda: N.set_dns("114.114.114.114", "114.114.115.115"))),
                      ("Google DNS", lambda: _run(app, "DNS", lambda: N.set_dns("8.8.8.8", "8.8.4.4"))),
                      ("自动获取", lambda: _run(app, "DNS", N.dns_auto))):
        bw = C.btn_width(label)
        bx -= bw
        C.Btn(surf, bx, y + S(20), bw, S(29), label, kind="secondary",
              on_click=cb)
        bx -= S(9)
    y += dns_h + S(18)

    # DoH 加密 DNS
    C.card(surf, x, y, cw, S(88))
    cv.create_text(x + S(16), y + S(24), text="DoH 加密 DNS", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    cv.create_text(x + S(16), y + S(52),
                   text="DNS over HTTPS：解析请求走加密通道，运营商无法窥探/劫持域名查询。需系统与公共 DNS 支持。",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    bx = x + cw - S(16)
    for label, kind, cb in (("启用 DoH", "secondary",
                             lambda: _run(app, "DoH", lambda: N.set_doh(True))),
                            ("禁用 DoH", "ghost",
                             lambda: _run(app, "DoH", lambda: N.set_doh(False)))):
        bw = C.btn_width(label)
        bx -= bw
        C.Btn(surf, bx, y + S(20), bw, S(29), label, kind=kind, on_click=cb)
        bx -= S(9)
    y += S(88) + S(18)

    # 一键重置（危险区）
    C.card(surf, x, y, cw, S(88), outline=T.LINE2)
    cv.create_text(x + S(16), y + S(24), text="网络重置", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    cv.create_text(x + S(16), y + S(52),
                   text="重置 Winsock / TCP-IP / 防火墙并重启网卡。需要重启电脑，所有网络配置回到初始状态。",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    bx = x + cw - S(16)
    bw = C.btn_width("网络诊断")
    bx -= bw
    C.Btn(surf, bx, y + S(20), bw, S(29), "网络诊断", kind="secondary",
          on_click=lambda: _run(app, "网络诊断", N.network_test))
    bx -= S(9)
    bw = C.btn_width("路由追踪")
    bx -= bw
    C.Btn(surf, bx, y + S(20), bw, S(29), "路由追踪", kind="secondary",
          on_click=lambda: _run(app, "路由追踪", N.traceroute))
    bx -= S(9)
    bw = C.btn_width("刷新 DNS 缓存")
    bx -= bw
    C.Btn(surf, bx, y + S(20), bw, S(29), "刷新 DNS 缓存", kind="secondary",
          on_click=lambda: _run(app, "刷新 DNS", N.flush_all_cache))
    bx -= S(9)
    bw = C.btn_width("一键网络重置")
    bx -= bw
    C.Btn(surf, bx, y + S(20), bw, S(29), "一键网络重置", kind="danger",
          on_click=lambda: _run(app, "网络重置", N.repair_network, risk=3))
    y += S(88) + S(18)

    # 分项重置
    C.card(surf, x, y, cw, S(88))
    cv.create_text(x + S(16), y + S(24), text="分项重置", fill=T.TEXT,
                   font=F.card_title, anchor="w")
    cv.create_text(x + S(16), y + S(52),
                   text="只重置单项，影响面小于一键重置：Winsock（软件异常）· TCP/IP（IP 异常）· 防火墙（规则混乱）。",
                   fill=T.TEXT3, font=F.caption, anchor="w")
    bx = x + cw - S(16)
    for label, cb in (("重置 Winsock", lambda: _run(app, "Winsock", N.reset_winsock, risk=2)),
                      ("重置 TCP/IP", lambda: _run(app, "TCP/IP", N.reset_tcpip, risk=2)),
                      ("防火墙默认", lambda: _run(app, "防火墙", N.reset_firewall, risk=2)),
                      ("清除代理", lambda: _run(app, "代理", N.reset_proxy, risk=2))):
        bw = C.btn_width(label)
        bx -= bw
        C.Btn(surf, bx, y + S(20), bw, S(29), label, kind="secondary",
              on_click=cb)
        bx -= S(9)
    y += S(88) + S(16)

    cv.create_text(x, y + S(6),
                   text="说明：带风险标签的操作在首次执行前会确认；"
                        "「一键网络重置」需重启电脑生效。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y


