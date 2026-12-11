# -*- coding: utf-8 -*-
"""启动画面（Splash）：终端矩阵风格。

视觉严格跟随现有设计令牌（theme.py）：深色底 #0A0E14、
青色强调 #22D3EE、SUNKEN 终端面板 + Consolas 等宽字体，与主界面
同一套设计语言。

结构：顶线 → 品牌区（LOGO + 名称 + 三色窗点）→ 终端日志面板
（首行 boot 固定 + 最近 3 条真实阶段日志 + 闪烁光标）→ 左下当前
阶段文字 + 右下大号百分比。

进度为**实时事件驱动**（主线程调用 set()）：
界面构建 → 页面预渲染（逐页计数）→ 启动自检 → 首批系统数据，
set() 把阶段文案追加进终端日志队列（真实进度，非假动画），
全部就绪后由 build_app 关闭本画面并显示主窗口。
"""
import tkinter as tk

from ui import theme as T
from ui.render import PILCanvas
from ui.draw import round_rect, app_icon_image
from ui.components import _ellipsize

_W = 480          # 设计像素宽度
_H = 300          # 设计像素高度
_FRAME_MS = 90    # 动画帧间隔

# 终端面板几何（设计像素）
_PX, _PY, _PW, _PH = 70, 130, 340, 130
_ROW0_Y = 156
_ROW_DY = 25

_BOOT_LINE = ("boot core modules", "ok [18/18]")   # 首行固定：18 核心模块


class Splash:
    def __init__(self, root):
        self.closed = False
        self.target = 0.06          # 目标进度（0..1，外部事件驱动，只前进）
        self.show = 0.0             # 显示进度（每帧向 target 平滑收敛）
        self.stage = "正在初始化程序框架…"
        self._phase = 0             # 帧相位：驱动光标闪烁
        self._photo = None
        self._logo = app_icon_image(T._s(52))   # 品牌区程序图标（一次加载，
        # 失败回落自绘 "U" 标记——与主界面侧栏品牌区同一处理链）
        self._log = []              # 最近 3 条阶段日志 [(text, frac), ...]

        self.F = T.fonts()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = T._s(_W), T._s(_H)
        self.w, self.h = w, h

        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2 - T._s(40)}")
        self.top.configure(bg=T.BASE)
        self.cv = tk.Canvas(self.top, width=w, height=h,
                            highlightthickness=0, bg=T.BASE)
        self.cv.pack()
        self._tick()

    # ------------------------------------------------------------ 对外
    def set(self, frac, stage=None):
        """推进目标进度与阶段文案（仅主线程调用）。"""
        self.target = max(self.target, min(1.0, float(frac)))
        if stage:
            self.stage = stage
            # 阶段变化 → 追加终端日志（真实事件流水，只留最近 3 条）
            if not self._log or self._log[-1][0] != stage:
                self._log.append([stage, self.target])
                if len(self._log) > 3:
                    del self._log[:-3]

    def close(self):
        self.closed = True
        try:
            self.top.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------ 动画
    def _tick(self):
        if self.closed:
            return
        self.show += (self.target - self.show) * 0.22      # 平滑逼近
        if abs(self.target - self.show) < 0.002:
            self.show = self.target
        self._phase = (self._phase + 1) % 8
        self._render()
        try:
            self.top.after(_FRAME_MS, self._tick)
        except Exception:
            self.closed = True

    def _render(self):
        try:
            self._draw()
        except Exception:
            pass        # 单帧失败不阻断启动流水线

    # ------------------------------------------------------------ 绘制
    def _draw(self):
        w, h = self.w, self.h
        F_ = self.F
        S_ = T._s
        mono = F_.mono_family
        pc = PILCanvas(w, h, bg=T.BASE)
        cv = pc

        # --- 顶部强调条
        cv.create_polygon(0, 0, w, 0, w, S_(2), 0, S_(2), fill=T.ACCENT)

        # --- 品牌区
        pad = S_(44)
        ly = S_(44)
        ls = S_(52)
        if self._logo is not None:
            cv.create_image(pad + ls / 2, ly + ls / 2, image=self._logo,
                            anchor="center")
        else:                       # 图标缺失时回落自绘 "U" 标记
            round_rect(cv, pad, ly, pad + ls, ly + ls, T.R_BTN, fill=T.ACCENT)
            cv.create_text(pad + ls / 2, ly + ls / 2, text="U", fill=T.TEXT_DARK,
                           font=(mono, -S_(26), "bold"), anchor="center")
        tx = pad + ls + S_(18)
        cv.create_text(tx, ly + S_(13), text="UKK 优化", fill=T.TEXT,
                       font=F_.brand, anchor="w")
        cv.create_text(tx, ly + S_(13 + 24), text="Windows 系统优化工具",
                       fill=T.TEXT3, font=F_.caption, anchor="w")

        # --- 右上角窗口三色点（呼应标题栏红黄绿）
        for i, c in enumerate((T.DANGER, T.WARN, T.OK)):
            cx = w - pad - S_(4) - i * S_(18)
            cv.create_oval(cx - S_(4), S_(56), cx + S_(4), S_(64), fill=c)

        # --- 终端日志面板
        round_rect(cv, S_(_PX), S_(_PY), S_(_PX + _PW), S_(_PY + _PH),
                   T.R_CARD, fill=T.SUNKEN, outline=T.LINE)
        f_line = (mono, -S_(13))
        in_x = S_(_PX + 20)
        st_x = S_(_PX + _PW - 20)

        # 行内容：首行 boot 固定；其后为最近 3 条真实阶段日志（不足留空）
        rows = [_BOOT_LINE]
        for i in range(3):
            if i < len(self._log):
                text, frac = self._log[i]
                text = _ellipsize(text, f_line, S_(280))
                done = frac < self.target            # 已被后续阶段超越 → ok
                rows.append((text, "ok" if done else "…"))
            else:
                rows.append(("", ""))

        for i, (text, stat) in enumerate(rows):
            ry = S_(_ROW0_Y + i * _ROW_DY)
            if text:
                cv.create_text(in_x, ry, text="$ " + text, fill=T.TEXT2,
                               font=f_line, anchor="w")
            if stat:
                cv.create_text(st_x, ry, text=stat, anchor="e", font=f_line,
                               fill=T.OK if stat == "ok" else T.ACCENT)

        # --- 左下：当前阶段文字（带省略号动画）
        # 动画点统一用全角省略号（U+2026）：与中文字符同字体同基线。
        # 此前混用 U+00B7 middle dot，由等宽字体渲染，与中文不在一条线上。
        text = self.stage.rstrip("….")
        dots = "" if self.show >= 0.995 else "…" * (self._phase % 4)
        cv.create_text(S_(_PX), S_(290),
                       text=_ellipsize(text + dots, F_.label, S_(280)),
                       fill=T.TEXT2, font=F_.label, anchor="w")

        # --- 右下：大号百分比 + 前方闪烁光标
        pct = int(round(self.show * 100))
        f_pct = (mono, -S_(20), "bold")
        pct_text = f"{pct}%"
        cv.create_text(w - S_(44), S_(288), text=pct_text, fill=T.ACCENT,
                       font=f_pct, anchor="e")
        if self._phase < 4:
            cx = w - S_(44) - F_.measure(pct_text, f_pct) - S_(12)
            cy = S_(288)
            cv.create_polygon(cx, cy - S_(10), cx + S_(9), cy - S_(10),
                              cx + S_(9), cy + S_(10),
                              cx, cy + S_(10), fill=T.ACCENT)

        # --- 上屏
        photo = pc.to_photo(quality="hi")
        self.cv.delete("all")
        self.cv.create_image(0, 0, image=photo, anchor="nw")
        self._photo = photo