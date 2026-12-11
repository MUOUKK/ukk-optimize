# -*- coding: utf-8 -*-
"""页面：垃圾清理

数据与操作全部来自 core.cleaner：
    CLEAN_ITEMS      22 个清理项定义（名称/描述/扫描/清理/是否默认安全）
    scan_all()       批量扫描（不查详情，快）
    clean_selected() 执行清理，返回 (释放字节, 报告行)

扫描与清理在后台线程执行，完成后置 app.need_redraw，
由主线程的定时任务统一重绘（Tk 只能在主线程操作）。
"""
import threading
import time

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

# 清理项风险等级。core 只区分「是否默认安全」，界面需要更细的分级，
# 故按"清理后是否可恢复/是否有连带影响"另行划分。
RISK = {
    "wu_cache": 1,          # 清后需重新下载更新
    "logs": 1,
    "browser": 1,           # 缓存丢失，首次打开网页变慢
    "delivery_opt": 1,
    "recyclebin": 2,        # 清后不可恢复
    "win_old": 3,           # 旧系统备份，清后不可恢复
}


class _State:
    def __init__(self):
        self.reset()

    def reset(self):
        self.scanned = False
        self.results = {}       # key -> (name, desc, size, count)
        self.checked = set()
        self.busy = ""          # "" | "scan" | "clean"
        self.elapsed = 0.0
        self.report = []
        self.last_clean = ""
        self.cur = ""           # 清理中的当前项提示文本


_state = _State()


def _fmt(n):
    try:
        from core.cleaner import fmt_size
        return fmt_size(int(n))
    except Exception:
        return "—"


# ---------------------------------------------------------------- 后台任务
def _probe(key):
    """单项探测：仅统计占用大小

    文件数需要完整遍历目录树（数万文件），实测使整体扫描从 2 分钟
    增至 4 分钟以上，故不在扫描阶段统计 —— 改由「详情」按需获取。
    """
    from core import cleaner
    name, desc, scanner, _sd, _c, _s = cleaner.CLEAN_ITEMS[key]
    try:
        size = scanner()
    except Exception:
        size = 0
    return name, desc, size, 0


def _scan(app):
    if _state.busy:
        return
    _state.busy = "scan"
    _state.cur = ""
    _state.results = {}
    _state.report = []
    app.log("垃圾清理：开始扫描", "INFO")
    app.request_redraw(0)           # 立即重绘：加载动画即刻出现

    def run():
        from concurrent.futures import ThreadPoolExecutor

        from core import cleaner
        t0 = time.time()
        keys = list(cleaner.CLEAN_ITEMS)
        pool = ThreadPoolExecutor(max_workers=12)     # 本机 16 核，I/O 密集可高并发
        try:
            futs = {k: pool.submit(_probe, k) for k in keys}
            for k, fu in futs.items():
                try:
                    name, desc, size, cnt = fu.result(timeout=180)
                except Exception:
                    continue
                if size > 0:
                    _state.results[k] = (name, desc, size, cnt)
                    # busy 期间界面只显示加载动画，逐项重绘无意义，
                    # 反而让主线程在扫描全程反复整页渲染（卡顿根源）。
        finally:
            pool.shutdown(wait=False)

        _state.elapsed = time.time() - t0
        _state.scanned = True
        _state.busy = ""
        try:
            safe = set(cleaner.get_safe_keys())
            _state.checked = {k for k in _state.results if k in safe}
        except Exception:
            pass
        total = sum(v[2] for v in _state.results.values())
        app.log(f"垃圾扫描完成：{len(_state.results)} 项可清理，"
                f"合计 {_fmt(total)}（用时 {_state.elapsed:.1f} 秒）", "OK")
        app.request_redraw()

    threading.Thread(target=run, daemon=True).start()


def on_show(app):
    """缓存命中进入本页时的钩子：预渲染画面可能早于扫描结果到位

    扫描属于重副作用任务，预渲染时被 _preloading 拦截跳过；
    缓存命中进入不会重跑 draw，这里补足：
    - 扫描/清理中：重绘以重建加载动画覆盖层（切走时图元被隐藏）；
    - 首次进入：自动扫描。
    """
    if _state.busy:
        app.request_redraw(0)       # 重绘 -> draw 内重建加载动画覆盖层
        return
    if not _state.scanned:
        _scan(app)
    else:
        app.request_redraw(0)


def _clean(app):
    if _state.busy or not _state.checked:
        return
    _state.busy = "clean"
    _state.cur = ""
    keys = sorted(_state.checked)
    app.log(f"垃圾清理：开始清理 {len(keys)} 项", "INFO")
    app.request_redraw(0)           # 立即重绘：清理加载动画即刻出现

    def run():
        from core import cleaner
        ok = False

        def on_progress(done, total, name):
            # 后台线程：更新提示文本，由共享加载动画循环平滑显示
            _state.cur = f"正在清理（{done}/{total}）…"
            app.log(f"垃圾清理：{name} 完成（{done}/{total}）", "INFO")

        pre_sizes = {k: v[2] for k, v in _state.results.items()}
        try:
            total, reports = cleaner.clean_selected(keys, on_progress,
                                                    pre_sizes=pre_sizes)
            ok = True
            _state.report = reports
            _state.last_clean = f"释放 {_fmt(total)}"
            app.log(f"清理完成：共释放 {_fmt(total)}", "OK")
        except Exception as e:
            app.log(f"清理失败: {e}", "ERROR")
        _state.busy = ""
        # 立即移除已清理项并刷新界面，不等重扫（重扫要 40 秒+，会让人误以为卡死）
        _state.results = {k: v for k, v in _state.results.items() if k not in set(keys)}
        _state.checked -= set(keys)
        if ok:
            app._pending_dialog = (
                "清理完成",
                [(f"成功释放 {_fmt(total)} 空间。", T.TEXT)] +
                [(r, T.TEXT3) for r in reports[:8]],
                [("完成", "primary", None)],
            )
        else:
            app._pending_dialog = (
                "清理失败",
                [("清理过程中出现错误，详情可查看底部日志。", T.WARN)],
                [("关闭", "primary", None)],
            )
        app.request_redraw()

        # 后台补扫剩余项大小，完成后静默刷新
        def rescan():
            try:
                res = cleaner.scan_all()
                _state.results = {k: v for k, v in res.items() if v[2] > 0}
            except Exception:
                pass
            app.request_redraw()

        threading.Thread(target=rescan, daemon=True).start()

    threading.Thread(target=run, daemon=True).start()


def _clean_confirm(app):
    """清理前检查：未勾选则提示；含中/高风险项（回收站/旧系统）需二次确认"""
    if not _state.checked:
        app.dialog(
            "未选择清理项",
            [("尚未勾选任何清理项。", T.TEXT2),
             ("请在下方列表中勾选要清理的项目后再试。", T.TEXT3)],
            [("知道了", "primary", None)],
        )
        return
    risky = [k for k in _state.checked if RISK.get(k, 0) >= 2]
    if not risky:
        _clean(app)
        return
    names = "、".join(_state.results[k][0] for k in risky
                      if k in _state.results)
    app.dialog(
        "确认清理高风险项",
        [("将清除以下不可恢复的项目：", T.TEXT),
         (names, T.WARN),
         ("中/高风险项清除后不可恢复，确定继续？", T.TEXT2)],
        [("取消", "secondary", None),
         ("确认清理", "danger", lambda: _clean(app))],
    )


# ---------------------------------------------------------------- 页面
def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    res = _state.results
    total_size = sum(v[2] for v in res.values()) if res else 0

    # 首次进入自动扫描一次（_scan 内部有 busy 判断，不会重复触发）。
    # 启动预加载渲染本页时跳过 —— 扫描是重副作用任务，仅用户真正进入时触发。
    if not _state.scanned and not _state.busy and not getattr(app, "_preloading", False):
        _scan(app)

    # ---------------- 统计条 ----------------
    stats = [
        (_fmt(total_size) if res else "—", "预估可释放", True),
        (str(len(res)) if _state.scanned else "—", "项可清理", False),
        (f"{_state.elapsed:.1f}s" if _state.elapsed else "—", "上次扫描耗时", False),
    ]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)

    # 右侧操作按钮（从右向左排布）
    busy = bool(_state.busy)
    bx = x + cw - S(18)
    pending = []
    for label, kind, act in (
        ("清理选中项", "primary", lambda: _clean_confirm(app)),
        ("取消全选", "secondary", lambda: (_state.checked.clear(),
                                         app.request_redraw())),
        ("一键全选", "secondary", lambda: (_state.checked.update(_state.results),
                                         app.request_redraw())),
        ("扫描" if _state.scanned else "开始扫描", "secondary", lambda: _scan(app)),
    ):
        bw = C.btn_width(label)
        bx -= bw
        pending.append((bx, bw, label, kind, act))
        bx -= S(9)

    for px, bw, label, kind, act in pending:
        C.Btn(surf, px, y + (bar_h - S(29)) / 2, bw, S(29), label,
              kind=kind, enabled=not busy, on_click=act)
    y += bar_h + S(18)

    # ---------------- 清理项表格 ----------------
    right = "勾选项将被清除，可随时重新扫描"
    if _state.last_clean:
        right = f"上次清理：{_state.last_clean}"
    C.section_title(surf, x, y, "清理项", right=right, right_x=x + cw)
    y += S(32)

    if _state.busy:
        # 扫描/清理期间只显示「加载中···」圆点动画，各项在完成后一次性出现。
        # 动画为共享 Tk 覆盖层：只更新文字，不触发整页 PIL 重渲染
        # （扫描 40 秒+，整页重绘动画会把主线程占满导致卡顿）。
        box_h = S(120)
        round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE)
        C.loading_dots(surf, x + S(24), y + S(30),
                       sub=lambda: ("正在扫描可清理内容…"
                                    if _state.busy == "scan"
                                    else (_state.cur or "正在清理…")))
        y += box_h + S(16)
    else:
        C.loading_kill(surf)
        rows = [(k, v[0], _fmt(v[2]), RISK.get(k, 0))
                for k, v in res.items()]

        if not rows:
            box_h = S(120)
            round_rect(cv, x, y, x + cw, y + box_h, T.R_CARD, fill=T.CARD,
                       outline=T.LINE)
            tip = ("尚未扫描。" if not _state.scanned else "未发现可清理项。")
            cv.create_text(x + cw / 2, y + box_h / 2,
                           text=tip + "点击右上角「开始扫描」检测可清理内容。",
                           fill=T.TEXT3, font=F.label)
            y += box_h + S(16)
        else:
            rows = _layout(surf, x, y, cw, rows, app)
            y += rows

    # ---------------- 风险说明 ----------------
    cv.create_text(x, y + S(8),
                   text="风险说明：无风险＝仅临时数据，系统会自动重建；"
                        "低风险＝可能导致个别程序首次启动变慢；"
                        "中/高风险＝清除后不可恢复，请确认后再操作。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y


def _layout(surf, x, y, cw, rows, app):
    """绘制表格：表头 + 数据行 + 行内组件，返回表格总高"""
    cv = surf.cv
    F = T.fonts()

    col_op = S(70)          # 操作
    col_risk = S(92)        # 风险
    col_size = S(96)        # 大小
    col_ck = S(36)          # 勾选
    head_h = S(34)
    row_h = S(38)

    # 从右向左定位各列右边界
    op_r = x + cw - S(12)
    risk_r = op_r - col_op - S(6)
    size_r = risk_r - col_risk - S(6)
    name_x = x + col_ck + S(6)

    table_h = head_h + len(rows) * row_h
    round_rect(cv, x, y, x + cw, y + table_h, T.R_CARD, fill=T.CARD,
               outline=T.LINE)
    cv.create_rectangle(x + 1, y + 1, x + cw - 1, y + head_h - 1, fill=T.SUNKEN)
    cv.create_line(x + 1, y + head_h, x + cw - 1, y + head_h, fill=T.LINE2)

    # 表头
    hy = y + head_h / 2
    cv.create_text(name_x, hy, text="清理项", fill=T.TEXT3,
                   font=F.table_head, anchor="w")
    cv.create_text(size_r, hy, text="大小", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(risk_r, hy, text="风险", fill=T.TEXT3,
                   font=F.table_head, anchor="e")
    cv.create_text(op_r, hy, text="操作", fill=T.TEXT3,
                   font=F.table_head, anchor="e")

    for i, (key, name, size, risk) in enumerate(rows):
        ry = y + head_h + i * row_h
        if i:
            cv.create_line(x + 1, ry, x + cw - 1, ry, fill=T.LINE)
        cy = ry + row_h / 2
        on = key in _state.checked

        cv.create_text(name_x, cy, text=name,
                       fill=T.TEXT if on else T.TEXT2,
                       font=(F.ui_family, -T._s(11.5), "bold"), anchor="w")
        cv.create_text(size_r, cy, text=size, fill=T.TEXT2,
                       font=F.num, anchor="e")
        C.risk_tag(surf, risk_r, cy - S(9), risk, anchor="e")

        # 行内组件（独立渲染并贴图）
        C.Checkbox(surf, x + S(12), cy - T._s(7), on=on,
                   on_toggle=lambda v, k=key: _toggle(app, k, v), data=key)
        bw = C.btn_width("详情", small=True)
        C.static_btn(surf, op_r - bw, cy - S(13), bw, S(25), "详情",
                     kind="ghost", small=True,
                     on_click=lambda k=key, n=name: _detail(app, k, n))

        # 整行可点击切换勾选
        surf.add(name_x - S(4), ry, x + cw - S(12), ry + row_h,
                 on_click=lambda r, k=key: _toggle(app, k,
                                                   k not in _state.checked),
                 data=f"row_{key}")
    return table_h + S(16)


def _toggle(app, key, value):
    if value:
        _state.checked.add(key)
    else:
        _state.checked.discard(key)
    app.request_redraw()


def _detail(app, key, name):
    """查看单项详情：文件数与占用最大的前几个文件，弹层展示"""
    def run():
        from core import cleaner
        try:
            cnt, top, _bases = cleaner.scan_detail(key)
            lines = [(f"共 {cnt:,} 个文件", T.TEXT2)]
            for path, size, _m in top[:8]:
                lines.append((f"{cleaner.fmt_size(size):>9}  {path}", T.TEXT2))
            if len(top) > 8:
                lines.append(("…（仅显示前 8 项）", T.TEXT3))
            # Tk 只能在主线程建窗：置标志由主线程 refresh 消费后弹层
            app._pending_dialog = (f"清理项详情 · {name}", lines,
                                   [("关闭", "primary", None)])
            app.request_redraw()
        except Exception as e:
            app.log(f"[{name}] 详情获取失败: {e}", "WARN")

    app.log(f"正在统计「{name}」详情…", "INFO")
    threading.Thread(target=run, daemon=True).start()
