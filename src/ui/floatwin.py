# -*- coding: utf-8 -*-
"""桌面悬浮监控窗（微星小飞机风格）：置顶小窗实时显示硬件指标

固定为实心深色面板：标题栏 + CPU / GPU / 内存 / 系统四组指标，逐行
「指标名 … 数值」点状引导线，数值按阈值变色（绿/青/黄/红）。

数据取自 app.snap（main.DataHub 快速组每秒、慢速组定期更新）。窗口为
无边框置顶，可拖动，点右上角 × 关闭。用户手动关闭经 on_close 回调通知
设置页，以便同步复选框状态。
"""
import tkinter as tk

from ui import theme as T

_s = T._s

_inst = None

# 显示分组配置（默认全开；设置页「悬浮窗显示项」可勾选）
_CONFIG = {"cpu": True, "gpu": True, "mem": True, "sys": True}

# 布局常量（缩放前像素值，绘制时经 _s 缩放）
TITLE_H = 26
SEC_H = 17
ROW_H = 19
PAD_BOT = 10
MARGIN = 12


def is_running():
    return _inst is not None


def get_items():
    """返回显示分组配置副本 {cpu, gpu, mem, sys: bool}"""
    return dict(_CONFIG)


def set_item(key, on):
    """切换某分组显示（活动实例下一帧自动生效）"""
    if key in _CONFIG:
        _CONFIG[key] = bool(on)


def start(app, on_close=None):
    """开启悬浮监控窗（已开启则忽略）。on_close：用户点 × 关闭时回调。"""
    global _inst
    if _inst is not None:
        return
    _inst = _Float(app, on_close)


def stop():
    """关闭悬浮监控窗（由设置页切换开关时调用，不触发 on_close）"""
    global _inst
    inst = _inst
    _inst = None
    if inst is not None:
        inst.destroy()


def _pct(v):
    try:
        return max(0, min(100, int(round(float(v)))))
    except (TypeError, ValueError):
        return None


def _load_color(p):
    if p is None:
        return T.TEXT3
    if p >= 85:
        return T.WARN
    if p < 40:
        return T.OK
    return T.ACCENT


def _temp_color(v, hot=70, crit=90):
    if v is None:
        return T.TEXT3
    if v >= crit:
        return T.DANGER
    if v >= hot:
        return T.WARN
    return T.OK


def _fmt(s):
    s = (s or "").strip()
    if not s or s in ("--", "—", "N/A", "?"):
        return None
    return s


def _build(snap):
    """按快照与显示配置生成 [(节标题, [(名称, 值, 颜色), ...]), ...]"""
    sections = []
    stat = snap.get("stat") or {}

    if _CONFIG["cpu"]:
        ct = _pct(snap.get("ctemp"))
        cu = _pct(snap.get("cpu"))
        freq = _fmt(stat.get("CPU 频率"))
        sections.append(("CPU", [
            ("温度", f"{ct} °C" if ct is not None else "--", _temp_color(ct)),
            ("使用率", f"{cu} %" if cu is not None else "--", _load_color(cu)),
            ("频率", freq or "--", T.TEXT),
        ]))

    if _CONFIG["gpu"]:
        gname = str(snap.get("gtemp_cap") or "")
        if gname and "未检测" not in gname:
            gt = _pct(snap.get("gtemp"))
            gu = _pct(snap.get("gutil"))
            rows = [
                ("温度", f"{gt} °C" if gt is not None else "--",
                 _temp_color(gt)),
                ("使用率", f"{gu} %" if gu is not None else "--",
                 _load_color(gu)),
                ("显存占用", _fmt(snap.get("gmem_cap")) or "--", T.TEXT),
                ("风扇转速", _fmt(snap.get("gfan")) or "--", T.TEXT),
                ("核心频率", _fmt(snap.get("gclock")) or "--", T.TEXT),
                ("功耗", _fmt(snap.get("gpower")) or "--", T.TEXT),
            ]
            sections.append((f"GPU · {gname[:22]}", rows))
        else:
            sections.append(("GPU", [("状态", "未检测到 NVIDIA 显卡", T.TEXT3)]))

    if _CONFIG["mem"]:
        mu = _pct(snap.get("mem"))
        sections.append(("内存", [
            ("使用率", f"{mu} %" if mu is not None else "--",
             _load_color(mu)),
            ("已用 / 总量", _fmt(snap.get("mem_cap")) or "--", T.TEXT),
        ]))

    if _CONFIG["sys"]:
        st = _pct(snap.get("stemp"))
        up = _fmt(stat.get("开机时长"))
        sections.append(("系统", [
            ("硬盘温度", f"{st} °C" if st is not None else "--",
             _temp_color(st, 55, 75)),
            ("开机时长", up or "--", T.TEXT),
        ]))

    return sections


def _h_for(secs):
    rows = sum(len(rows) for _, rows in secs)
    return _s(TITLE_H + 4 + SEC_H * len(secs) + ROW_H * rows + PAD_BOT)


def _stext(cv, x, y, text, fill, font, anchor="w"):
    cv.create_text(x, y, text=text, fill=fill, font=font, anchor=anchor)


class _Float:
    def __init__(self, app, on_close):
        self.app = app
        self.on_close = on_close
        self.W = _s(232)
        self.H = _s(60)
        self._drag = None
        self._close_pending = False
        self._close_rect = None

        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.configure(bg=T.SUNKEN)
        try:
            self.top.attributes("-topmost", True)
        except Exception:
            pass
        sw = self.top.winfo_screenwidth()
        px = max(0, sw - self.W - _s(20))
        self.top.geometry(f"{self.W}x{self.H}" f"+{px}+{_s(90)}")

        self.cv = tk.Canvas(self.top, width=self.W, height=self.H,
                            bg=T.SUNKEN, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self._press)
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", self._release)

        self._tick()

    # ------------------------------------------------------------ 刷新
    def _tick(self):
        try:
            if not self.top.winfo_exists():
                return
        except Exception:
            return
        try:
            self._draw()
        except Exception:
            pass
        try:
            self.top.after(1000, self._tick)
        except Exception:
            pass

    def _draw(self):
        cv = self.cv
        F = T.fonts()
        snap = getattr(self.app, "snap", {}) or {}
        secs = _build(snap)

        need = _h_for(secs)
        if need != self.H:
            self.H = need
            try:
                self.top.geometry(f"{self.W}x{self.H}")
                cv.configure(width=self.W, height=self.H)
            except Exception:
                pass

        cv.delete("all")
        W, H = self.W, self.H

        cv.create_rectangle(0, 0, W, H, fill=T.SUNKEN, outline=T.LINE)
        cv.create_rectangle(0, 0, W, _s(TITLE_H), fill=T.CARD, outline="")
        cv.create_line(0, _s(TITLE_H), W, _s(TITLE_H), fill=T.LINE)
        _stext(cv, _s(MARGIN), _s(TITLE_H // 2), text="UKK 硬件监控",
               fill=T.TEXT, font=F.label, anchor="w")
        self._close_rect = (W - _s(24), _s(2), W - _s(4), _s(22))
        _stext(cv, W - _s(14), _s(TITLE_H // 2), text="×", fill=T.TEXT3,
               font=(F.ui_family, -_s(15), "bold"), anchor="center")

        y = _s(TITLE_H + 4)
        for title, rows in secs:
            _stext(cv, _s(MARGIN), y + _s(SEC_H // 2), text=title,
                   fill=T.ACCENT, font=F.caption, anchor="w")
            y += _s(SEC_H)
            for label, val, colr in rows:
                self._row(F, y, label, val, colr)
                y += _s(ROW_H)

    def _row(self, F, y, label, val, colr):
        cv = self.cv
        W = self.W
        center = y + _s(ROW_H // 2)
        _stext(cv, _s(MARGIN), center, text=label, fill=T.TEXT2,
               font=F.caption, anchor="w")
        label_w = sum(_s(11) if ord(c) > 127 else _s(6) for c in label)
        val_w = len(val) * _s(7)
        lx0 = _s(MARGIN) + label_w + _s(7)
        lx1 = W - _s(MARGIN) - val_w - _s(7)
        if lx1 > lx0:
            cv.create_line(lx0, center, lx1, center, fill=T.LINE,
                           dash=(1, 3))
        font = F.num if val.isascii() else F.caption
        _stext(cv, W - _s(MARGIN), center, text=val, fill=colr,
               font=font, anchor="e")

    # ------------------------------------------------------------ 交互
    def _in_close(self, x, y):
        if not self._close_rect:
            return False
        x0, y0, x1, y1 = self._close_rect
        return x0 <= x <= x1 and y0 <= y <= y1

    def _press(self, e):
        if self._in_close(e.x, e.y):
            self._close_pending = True
            self._drag = None
            return
        self._close_pending = False
        self._drag = (e.x_root - self.top.winfo_x(),
                      e.y_root - self.top.winfo_y())

    def _move(self, e):
        if self._drag:
            try:
                self.top.geometry(f"+{e.x_root - self._drag[0]}"
                                  f"+{e.y_root - self._drag[1]}")
            except Exception:
                pass

    def _release(self, e):
        if self._close_pending and self._in_close(e.x, e.y):
            self._close_by_user()
            return
        self._drag = None

    def _close_by_user(self):
        cb = self.on_close
        stop()
        if cb:
            cb()

    def destroy(self):
        try:
            self.top.destroy()
        except Exception:
            pass