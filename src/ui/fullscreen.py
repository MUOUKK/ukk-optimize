# -*- coding: utf-8 -*-
"""全屏实时监控（仪表盘「全屏模式」）

独立无边框全屏窗口，四区布局展示系统全部实时数据：
  性能趋势（折线大卡）/ 温度监控（阈值变色条）/ 占用与存储（条形）
  / 实时数值（数字卡）

数据全部来自 App.snap（DataHub 双速采集），本模块只做展示层，
不新增采集线程。卡片显隐可勾选并持久化到 config/fs_monitor.json。
图形规范：利用率 = 折线；温度/占用 = 百分比条；计量值 = 数字。

刷新策略：卡片背景/标题等静态部分只在布局时画一次；
每秒只更新 Metric 小图与带 tag 的动态文本，避免 Canvas 图元累积。
"""
import ctypes
import json
import os
import tkinter as tk

from ui import components as C
from ui import theme as T
from ui.draw import Surface, round_rect

S = T.S


def _cfg_file():
    from core.utils import app_root
    return os.path.join(app_root(), "config", "fs_monitor.json")


# 卡片注册表：(key, 名称)。顺序 = 勾选面板顺序
CARD_DEFS = [
    ("cpu", "CPU 利用率"), ("gutil", "GPU 利用率"), ("netd", "网络速率"),
    ("ctemp", "CPU 温度"), ("gtemp", "GPU 温度"), ("stemp", "固态温度"),
    ("btemp", "主板温度"),
    ("mem", "内存"), ("gmem", "GPU 显存"), ("disk", "磁盘分区"),
    ("fcpu", "CPU 频率"), ("fgpu", "GPU 频率"), ("power", "GPU 功耗"),
    ("fan", "GPU 风扇"), ("net", "网络速率"), ("proc", "进程 / 线程"),
    ("bat", "电池"), ("up", "开机时长"),
    ("ndown", "下行速率"), ("nup", "上行速率"),
    ("cores", "处理器核心"), ("ram", "物理内存"),
]

_NUM_KEYS = ["fcpu", "fgpu", "power", "fan", "net", "ndown", "nup",
             "proc", "bat", "up", "cores", "ram"]
_NUM_SRC = {
    "fcpu": ("stat", "CPU 频率"),
    "fgpu": ("snap", "gclock"),
    "power": ("snap", "gpower"),
    "fan": ("snap", "gfan"),
    "net": ("stat", "网络"),
    "ndown": ("stat", "下行速率"),
    "nup": ("stat", "上行速率"),
    "cores": ("stat", "处理器核心"),
    "ram": ("stat", "物理内存"),
    "proc": ("stat", "进程 / 线程"),
    "bat": ("stat", "电池"),
    "up": ("stat", "开机时长"),
}


def load_visible():
    """读取持久化的卡片显隐配置（损坏/缺失 → 全部显示）"""
    try:
        with open(_cfg_file(), encoding="utf-8") as f:
            d = json.load(f)
        vis = d.get("cards") if isinstance(d, dict) else None
        if isinstance(vis, dict):
            return {k: bool(vis.get(k, True)) for k, _ in CARD_DEFS}
    except Exception:
        pass
    return {k: True for k, _ in CARD_DEFS}


def save_visible(vis):
    try:
        path = _cfg_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"cards": vis}, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def _gmem_ratio(cap):
    """从 "5.4 GB / 16.0 GB" 解析占用比；失败返回 None"""
    try:
        a, b = str(cap).split(" / ")
        used = float(a.replace("GB", "").strip())
        total = float(b.replace("GB", "").strip())
        if total > 0:
            return used / total
    except Exception:
        pass
    return None


def _f(v):
    """安全转 float（snap 中温度/占用可能为 "N/A" 或 None）"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class FullscreenMonitor:
    """全屏监控窗口。open() 为唯一入口，重复调用复用现存窗口。"""

    _instance = None

    def __init__(self, app):
        self.app = app
        self.visible = load_visible()
        self._picker_open = False
        self._after = None
        self._metrics = {}          # key -> Metric
        self._checks = []           # picker 的 Checkbox 实例（顺序同 CARD_DEFS）
        self._geom = {}             # 布局缓存（供 refresh 用）

        self.sw = app.root.winfo_screenwidth()
        self.sh = app.root.winfo_screenheight()

        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.configure(bg=T.MAIN)
        self.top.geometry(f"{self.sw}x{self.sh}+0+0")
        self.top.bind("<Escape>", self._on_escape)

        cv = tk.Canvas(self.top, bg=T.MAIN, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        self.cv = cv
        self.surf = Surface(cv, T.MAIN)
        self.surf.attach()

        self._bind_owner()

        self._build()
        FullscreenMonitor._instance = self
        self._loop()

    # ------------------------------------------------ 窗口管理

    def _bind_owner(self):
        """绑定主窗口为 owner：z 序随主窗口同进同退（同弹窗规范）"""
        try:
            # 须先映射窗口（wrapper 已创建），否则 wm_frame() 返回空串、
            # _top_hwnd 拿到空句柄，SetWindowLongPtrW 落在句柄 0 上静默失败
            self.top.update_idletasks()

            def _h(p):
                return (p.value if isinstance(p, ctypes.c_void_p)
                        else (p or 0))
            u32 = ctypes.windll.user32
            u32.SetWindowLongPtrW.restype = ctypes.c_void_p
            u32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                              ctypes.c_void_p]
            u32.GetWindowLongPtrW.restype = ctypes.c_void_p
            u32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            owner = _h(self.app._hwnd())
            h = _h(self.app._top_hwnd(self.top))
            u32.SetWindowLongPtrW(ctypes.c_void_p(h), -8,
                                  ctypes.c_void_p(owner))
            ok = (_h(u32.GetWindowLongPtrW(ctypes.c_void_p(h), -8)) == owner)
            if not ok:
                self.top.attributes("-topmost", True)
        except Exception:
            try:
                self.top.attributes("-topmost", True)
            except Exception:
                pass

    def _on_escape(self, _e=None):
        if self._picker_open:
            self._close_picker()
        else:
            self._close()

    def _close(self):
        if self._after:
            try:
                self.top.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        FullscreenMonitor._instance = None
        try:
            self.top.destroy()
        except Exception:
            pass

    # ------------------------------------------------ 布局与绘制

    def _clear(self):
        self.cv.delete("all")
        self.surf.regions = []
        self._metrics = {}
        self._geom = {}

    def _build(self):
        """按可见卡片计算分区布局：静态框架画一次 + 创建 Metric"""
        cv, surf = self.cv, self.surf
        F = T.fonts()
        sw, sh = self.sw, self.sh
        mx = S(20)
        gap = S(14)
        W = sw - mx * 2
        vis = self.visible

        # ---- 顶栏 ----
        th = S(58)
        round_rect(cv, mx, S(16), mx + W, S(16) + th, T.R_CARD,
                   fill=T.CARD, outline=T.LINE2)
        cv.create_text(mx + S(16), S(16) + th / 2 - S(2),
                       text="系统实时数据", fill=T.TEXT, font=F.h1, anchor="w")
        tw = F.measure("系统实时数据", F.h1)
        cv.create_text(mx + S(16) + tw + S(10), S(16) + th / 2 + S(13),
                       text="全屏模式 · 实时刷新", fill=T.TEXT3,
                       font=F.sub, anchor="w")
        bx = mx + W - S(14)
        for label, kind, cb in (("Esc 退出", "secondary", self._close),
                                ("自定义", "primary", self._open_picker)):
            bw = C.btn_width(label)
            bx -= bw
            C.Btn(surf, bx, S(16) + (th - S(30)) / 2, bw, S(30), label,
                  kind=kind, on_click=cb)
            bx -= S(9)

        y = S(16) + th + S(16)

        # ---- 动态高度分配：内容铺满屏幕，页脚贴底 ----
        # 各固定区高度按可见性累计，剩余空间全部给折线大卡（区1）
        foot_h = S(34)
        fixed_h = 0
        if any(vis.get(k) for k in ("ctemp", "gtemp", "stemp", "btemp")):
            fixed_h += S(36) + S(130) + S(18)          # 区2 整区
        if any(vis.get(k) for k in ("mem", "gmem", "disk")):
            fixed_h += S(36) + S(130) + S(18)          # 区3 整区
        _keys4_vis = [k for k in _NUM_KEYS if vis.get(k)]
        if _keys4_vis:
            fixed_h += S(36) + ((len(_keys4_vis) + 3) // 4) * (S(46) + S(8)) + S(10)
        h1 = max(S(280), sh - y - foot_h - fixed_h - S(36) - S(18))

        # ---- 区1 性能趋势（折线大卡，动态列数）----
        keys1 = [k for k in ("cpu", "gutil", "netd") if vis.get(k)]
        if keys1:
            self._section(y, "性能趋势", "折线 · 核心指标")
            y += S(36)
            cw = (W - gap * (len(keys1) - 1)) / len(keys1) if len(keys1) > 1 else W
            defs1 = {"cpu": ("CPU 利用率", T.ACCENT, "%"),
                     "gutil": ("GPU 利用率", T.INFO, "%"),
                     "netd": ("网络速率", T.OK, "")}
            for i, k in enumerate(keys1):
                nm, c, un = defs1[k]
                self._metrics[k] = C.Metric(
                    surf, mx + i * (cw + gap), y, cw, h1, nm, "--", un,
                    "正在采集…", color=T.TEXT, line_color=c)
            y += h1 + S(18)

        # ---- 区2 温度监控（阈值变色条）----
        keys2 = [k for k in ("ctemp", "gtemp", "stemp", "btemp")
                 if vis.get(k)]
        if keys2:
            self._section(y, "温度监控", "百分比条 · 阈值变色")
            y += S(36)
            cw = (W - gap * (len(keys2) - 1)) / len(keys2) if len(keys2) > 1 else W
            h2 = S(130)
            names = {"ctemp": "CPU 温度", "gtemp": "GPU 温度",
                     "stemp": "固态温度", "btemp": "主板温度"}
            for i, k in enumerate(keys2):
                self._metrics[k] = C.Metric(
                    surf, mx + i * (cw + gap), y, cw, h2, names[k],
                    "--", "°C", "正在读取…", color=T.TEXT2, line_color=T.OK)
            y += h2 + S(18)

        # ---- 区3 占用与存储（3 卡，百分比条）----
        keys3 = [k for k in ("mem", "gmem", "disk") if vis.get(k)]
        if keys3:
            self._section(y, "占用与存储", "百分比条")
            y += S(36)
            cw = (W - gap * (len(keys3) - 1)) / len(keys3) if len(keys3) > 1 else W
            h3 = S(130)
            for i, k in enumerate(keys3):
                x = mx + i * (cw + gap)
                if k == "disk":
                    self._geom["disk"] = (x, y, cw, h3)
                    self._draw_disk_static(x, y, cw, h3)
                    self._draw_disk_rows(x, y, cw, h3, [])
                elif k == "mem":
                    self._metrics[k] = C.Metric(
                        surf, x, y, cw, h3, "内存", "--", "%", "正在采集…",
                        color=T.TEXT, line_color=T.ACCENT)
                else:
                    self._metrics[k] = C.Metric(
                        surf, x, y, cw, h3, "GPU 显存", "--", "%", "正在检测…",
                        color=T.TEXT, line_color=T.INFO)
            y += h3 + S(18)

        # ---- 区4 实时数值（数字卡，4 列）----
        keys4 = [k for k in _NUM_KEYS if vis.get(k)]
        if keys4:
            self._section(y, "实时数值", "数字卡")
            y += S(36)
            cols = 4
            cw = (W - gap * (cols - 1)) / cols
            rh = S(46)
            names = dict(CARD_DEFS)
            for i, k in enumerate(keys4):
                r, c = divmod(i, cols)
                x = mx + c * (cw + gap)
                ry = y + r * (rh + S(8))
                round_rect(cv, x, ry, x + cw, ry + rh, T.R_CARD,
                           fill=T.CARD, outline=T.LINE2)
                cv.create_text(x + S(14), ry + rh / 2, text=names[k],
                               fill=T.TEXT2, font=F.label, anchor="w")
                cv.create_text(x + cw - S(14), ry + rh / 2, text="—",
                               fill=T.TEXT, font=F.num_bold, anchor="e",
                               tags=f"num:{k}")
            rows = (len(keys4) + cols - 1) // cols
            y += rows * (rh + S(8)) + S(10)

        cv.create_text(mx, min(y + S(6), sh - S(12)),
                       text="折线 = 趋势型 · 条形 = 占用/温度型 · 数字 = 计量型"
                            "　|　「自定义」勾选卡片显隐并自动记住",
                       fill=T.TEXT3, font=F.note, anchor="w")

    def _section(self, y, title, note):
        """分节标题：Tk 原生直绘（本窗口无整页 PIL 管线，surf.cv 为
        None，不能复用 C.section_title——它依赖 PIL 接口画色条）。
        坐标与 components.section_title 保持一致。"""
        F = T.fonts()
        x = S(20)
        round_rect(self.cv, x, y + S(3), x + S(4), y + S(17), S(2),
                   fill=T.ACCENT)
        self.cv.create_text(x + S(14), y + S(10), text=title, fill=T.TEXT,
                            font=F.section, anchor="w")
        self.cv.create_text(self.sw - S(20), y + S(10), text=note,
                            fill=T.TEXT3, font=F.section_r, anchor="e")

    def _draw_disk_static(self, x, y, w, h):
        """磁盘卡静态部分：背景 + 标题（只在布局时画一次）"""
        F = T.fonts()
        round_rect(self.cv, x, y, x + w, y + h, T.R_CARD, fill=T.CARD,
                   outline=T.LINE2)
        self.cv.create_text(x + S(16), y + S(20), text="磁盘分区",
                            fill=T.TEXT2, font=F.label, anchor="w")

    def _draw_disk_rows(self, x, y, w, h, disks):
        """磁盘卡动态部分：卷数 + 每盘一行 mini 条（tag 局部重绘）"""
        cv = self.cv
        F = T.fonts()
        cv.delete("fsdisk")
        cv.create_text(x + w - S(16), y + S(20),
                       text=f"{len(disks)} 个卷" if disks else "正在读取…",
                       fill=T.TEXT3, font=F.caption, anchor="e",
                       tags="fsdisk")
        bx, bw = x + S(16), w - S(32)
        ry = y + S(38)
        for d in disks[:5]:
            letter = (d.get("letter") or "?").strip()
            label = (d.get("label") or "").strip()
            nm = f"{letter} {label}".strip()
            pct = _f(d.get("pct"))
            ratio = (pct / 100.0) if pct is not None else 0.0
            ratio = max(0.0, min(1.0, ratio))
            cv.create_text(bx, ry + S(9), text=nm[:14], fill=T.TEXT,
                           font=F.num, anchor="w", tags="fsdisk")
            cv.create_text(bx + bw, ry + S(9),
                           text=f"{d.get('used', '—')} / {d.get('total', '—')}",
                           fill=T.TEXT2, font=F.num, anchor="e", tags="fsdisk")
            cv.create_rectangle(bx, ry + S(16), bx + bw, ry + S(22),
                                fill=T.SUNKEN, outline="", tags="fsdisk")
            if ratio > 0:
                cv.create_rectangle(bx, ry + S(16),
                                    bx + max(2, bw * ratio), ry + S(22),
                                    fill=T.TEXT3, outline="", tags="fsdisk")
            ry += S(28)
            if ry > y + h - S(26):
                break

    # ------------------------------------------------ 数据刷新

    def _loop(self):
        if not self.top.winfo_exists():
            return
        try:
            if not self._picker_open:
                self._refresh()
        except Exception:
            pass
        self._after = self.top.after(1000, self._loop)

    def _refresh(self):
        snap = dict(self.app.snap or {})
        st = snap.get("stat") or {}
        m = self._metrics
        vis = self.visible

        if "cpu" in m:
            m["cpu"].set(snap.get("cpu", "--"),
                         values=snap.get("cpu_hist") or [],
                         caption=snap.get("cpu_cap") or "",
                         color=snap.get("cpu_color") or T.ACCENT,
                         line_color=T.ACCENT)
        if "gutil" in m:
            m["gutil"].set(snap.get("gutil", "--"),
                           values=snap.get("gutil_hist") or [],
                           caption=snap.get("gmem_cap") or "",
                           color=T.INFO, line_color=T.INFO)
        if "netd" in m:
            hist = snap.get("neth") or []
            mx = max(hist) if hist else 0.0
            vals = [v / mx for v in hist] if mx > 0 else []
            down = st.get("下行速率")
            net_all = st.get("网络")
            m["netd"].set(down or net_all or "--", values=vals,
                          caption=(net_all or
                                   ("下行 · 实时速率" if down else
                                    "速率数据暂不可用")),
                          color=T.TEXT, line_color=T.OK)
        for k in ("ctemp", "gtemp", "stemp", "btemp"):
            if k in m:
                v = _f(snap.get(k))
                state = snap.get(f"{k}_state")
                line = (state[1] if isinstance(state, (tuple, list))
                        else T.OK)
                m[k].set(value=f"{v:.0f}" if v is not None else "N/A",
                         ratio=(v / 100.0) if v is not None else None,
                         state=state,
                         caption=(f"ACPI 热区 · 实时" if k == "btemp"
                                  else snap.get(f"{k}_cap") or ""),
                         line_color=line)
        if "mem" in m:
            v = _f(snap.get("mem"))
            # 内存属占用型：用百分比条（ratio），不传 values 历史以免
            # 走 sparkline（历史初值全 0 会渲染成底部满宽线）
            m["mem"].set(value=f"{v:.0f}" if v is not None else "--",
                         caption=snap.get("mem_cap") or "",
                         ratio=(v / 100.0) if v is not None else None,
                         line_color=T.ACCENT)
        if "gmem" in m:
            cap = snap.get("gmem_cap") or ""
            r = _gmem_ratio(cap)
            m["gmem"].set(value=f"{r * 100:.0f}" if r is not None else "--",
                          caption=cap, ratio=r, line_color=T.INFO)

        if vis.get("disk") and "disk" in self._geom:
            x, y, w, h = self._geom["disk"]
            self._draw_disk_rows(x, y, w, h, snap.get("disk") or [])

        for k in _NUM_KEYS:
            if not vis.get(k):
                continue
            src, key = _NUM_SRC[k]
            v = (st.get(key) if src == "stat" else snap.get(key)) or "—"
            self.cv.itemconfigure(f"num:{k}", text=str(v)[:26])

    # ------------------------------------------------ 自定义浮层

    def _open_picker(self):
        if self._picker_open:
            return
        self._picker_open = True
        cv, surf = self.cv, self.surf
        F = T.fonts()
        # 清空主画面（确定/取消后 _build 重建）
        cv.delete("all")
        surf.regions = []
        self._metrics = {}

        sw, sh = self.sw, self.sh
        cv.create_rectangle(0, 0, sw, sh, fill=T.BASE, outline="")

        pw, gap = S(560), S(14)
        rows = (len(CARD_DEFS) + 1) // 2
        ph = S(52) + rows * S(30) + S(64)
        px, py = (sw - pw) / 2, (sh - ph) / 2
        round_rect(cv, px, py, px + pw, py + ph, T.R_CARD, fill=T.CARD,
                   outline=T.LINE2)
        cv.create_text(px + S(20), py + S(30), text="自定义显示项",
                       fill=T.TEXT, font=F.card_title, anchor="w")
        cv.create_text(px + pw - S(20), py + S(30),
                       text="取消勾选即隐藏对应卡片",
                       fill=T.TEXT3, font=F.caption, anchor="e")

        self._checks = []
        colw = (pw - S(40) - gap) / 2
        for i, (k, nm) in enumerate(CARD_DEFS):
            r, c = divmod(i, 2)
            cx = px + S(20) + c * (colw + gap)
            cy = py + S(52) + r * S(30)
            ck = C.Checkbox(surf, cx, cy + S(2), on=bool(self.visible.get(k)))
            cv.create_text(cx + S(22), cy + S(9), text=nm, fill=T.TEXT,
                           font=F.label, anchor="w")
            self._checks.append(ck)

        by = py + ph - S(46)
        bx = px + pw - S(16)
        for label, kind, cb in (("确定", "primary", self._picker_ok),
                                ("取消", "secondary", self._close_picker),
                                ("恢复默认", "secondary", self._picker_reset)):
            bw = C.btn_width(label)
            bx -= bw
            C.Btn(surf, bx, by, bw, S(30), label, kind=kind, on_click=cb)
            bx -= S(9)

    def _picker_reset(self):
        for ck in self._checks:
            ck.set(True)

    def _picker_ok(self):
        for i, ck in enumerate(self._checks):
            self.visible[CARD_DEFS[i][0]] = bool(ck.on)
        if not any(self.visible.values()):
            self.visible = {k: True for k, _ in CARD_DEFS}
        save_visible(self.visible)
        self._close_picker()

    def _close_picker(self):
        self._picker_open = False
        self._checks = []
        self._clear()
        self._build()
        self._refresh()


def open_monitor(app):
    """打开全屏监控（已开则置前）。

    命名注意：不能叫 open —— 模块级函数会遮蔽本模块命名空间里的
    内建 open，导致 load_visible/save_visible 里的 open(path, "w")
    实际调到本函数抛 TypeError，被 except 吞掉表现为「保存永远失败」。
    """
    inst = FullscreenMonitor._instance
    if inst is not None:
        try:
            if inst.top.winfo_exists():
                inst.top.deiconify()
                inst.top.lift()
                return inst
        except Exception:
            pass
    return FullscreenMonitor(app)
