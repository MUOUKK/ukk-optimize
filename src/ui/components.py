# -*- coding: utf-8 -*-
"""组件库：全部绘制在 PIL 画布上（超采样抗锯齿）

## 局部重绘的处理

PIL 是烧录式渲染，无法像 tkinter Canvas 那样按 tag 删除单个图元。
因此**需要局部更新的组件**（按钮悬停、开关切换、指标卡刷新）改为
「各自渲染一张独立小图，再贴到所属画布」—— 既解决更新问题，
也把每次重绘的代价限制在组件自身大小内（远小于整页）。

页面级元素（分段标题、卡片、日志面板、数据表）仍直接画在主画布上。
"""
from . import theme as T
from .draw import blit_widget, progress, round_rect, sparkline
from .render import PILCanvas

F = T.fonts
S = T.S
_s = T._s


# ============================================================ 按钮
def static_btn(surf, x, y, w, h, text, kind="secondary", small=True,
               on_click=None, enabled=True):
    """表格行内静态按钮：直接画进页面主图（无独立小图/PhotoImage）。

    表格一页可有上百个行内按钮，各建独立 PILCanvas + PhotoImage 的
    开销达 1~2 秒（整页重绘卡顿主因）。静态按钮渲染 ~0.1ms/个，
    代价是悬停无高亮——行内小按钮可接受。点击经由 surf.add 命中。
    返回按钮矩形 (x, y, w, h)。
    """
    cv = surf.cv
    bg, bg_hi, fg, bd = Btn.STYLE[kind]
    if not enabled:
        bg, fg, bd = T.CARD, T.TEXT3, T.LINE
    elif bg is None:                      # ghost
        bg = ""
    f = F().btn_sm if small else F().btn
    round_rect(cv, x, y, x + w, y + h, h / 2, fill=bg or "",
               outline=bd)
    cv.create_text(x + w / 2, y + h / 2, text=text, fill=fg, font=f)
    if on_click and enabled:
        surf.add(x, y, x + w, y + h,
                 on_click=lambda r: on_click(), data=f"sbtn:{text}")
    return (x, y, w, h)


class Btn:
    """变体：primary 主操作 / secondary 次操作 / danger 危险 / ghost 幽灵"""

    STYLE = {
        "primary":   (T.ACCENT, T.ACCENT_HI, T.TEXT_DARK, T.ACCENT),
        "secondary": (T.CARD, T.HOVER, T.TEXT, T.LINE2),
        "danger":    (T.DANGER_BG2, "#2A1A1C", T.DANGER, "#5B2B2B"),
        "ghost":     (None, T.HOVER, T.TEXT2, T.LINE),
        "select":    (T.ACCENT, T.ACCENT_HI, T.TEXT, T.ACCENT),
    }

    def __init__(self, surf, x, y, w, h, text, kind="secondary",
                 on_click=None, enabled=True, font=None, small=False,
                 pill=False):
        self.s = surf
        self.bg, self.bg_hi, self.fg, self.bd = self.STYLE[kind]
        self.x = int(round(x))
        self.y = int(round(y))
        self.w = max(1, int(round(w)))
        self.h = max(1, int(round(h)))
        self.text = text
        self.kind = kind
        self.enabled = enabled
        self.pill = pill
        if font:
            self.font = font
        elif small:
            self.font = F().btn_sm
        else:
            self.font = F().btn_primary if kind == "primary" else F().btn
        self.state = "normal"
        self.pc = PILCanvas(self.w, self.h, None)
        self.item = None
        self.photo = None
        self.draw()
        if self.enabled:
            surf.add(self.x, self.y, self.x + self.w, self.y + self.h,
                     on_click=lambda r: on_click and on_click(),
                     on_hover=self._hover)

    def _hover(self, r, on, pressed=False):
        self.state = ("pressed" if pressed else "hover") if on else "normal"
        self.draw()

    def draw(self):
        pc = self.pc
        pc.reset()
        bg = self.bg_hi if self.state != "normal" else self.bg
        fg = self.fg
        bd = T.LINE3 if self.state == "hover" else self.bd
        if not self.enabled:
            bg, fg, bd = T.CARD, T.TEXT3, T.LINE
        if bg is None:                      # ghost
            bg = T.HOVER if self.state != "normal" else ""
        round_rect(pc, 0, 0, self.w, self.h, self.h / 2,
                   fill=bg or "", outline=bd)
        pc.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg,
                       font=self.font)
        self.item, self.photo = blit_widget(self.s.canvas, pc, self.x,
                                            self.y, self.item,
                                            tag=getattr(self.s, "widget_tag",
                                                        "widget"),
                                            owner=self)

    def set_enabled(self, v):
        self.enabled = v
        self.draw()


def btn_width(text, small=False, kind="secondary"):
    """按文字估算按钮宽度（设计像素）

    .btn    padding 0 13px
    .btn.sm padding 0 10px
    """
    if small:
        f = F().btn_sm
        pad = _s(22)
    else:
        f = F().btn_primary if kind == "primary" else F().btn
        pad = _s(28)
    return F().measure(text, f) + pad


# ============================================================ 开关
class Switch:
    """表示「当前是否已优化」，与执行动作的按钮是两件事，不合并"""

    def __init__(self, surf, x, y, on=False, on_toggle=None):
        self.s = surf
        self.x = int(round(x))
        self.y = int(round(y))
        self.on = bool(on)
        self.on_toggle = on_toggle
        self.W, self.H = _s(38), _s(21)
        self.pc = PILCanvas(self.W, self.H, surf.bg)
        self.item = None
        self.photo = None
        self.draw()
        surf.add(self.x, self.y - _s(4), self.x + self.W, self.y + self.H + _s(4),
                 on_click=self._click, cursor="hand2")

    def _click(self, _):
        self.on = not self.on
        self.draw()
        if self.on_toggle:
            self.on_toggle(self.on)

    def draw(self):
        pc = self.pc
        pc.reset()
        w, h = self.W, self.H
        round_rect(pc, 0, 0, w, h, h / 2,
                   fill=T.ACCENT_DIM if self.on else "#2A3442")
        knob = h - _s(5)
        cx = (w - knob - _s(2.5)) if self.on else _s(2.5)
        pc.create_oval(cx, _s(2.5), cx + knob, _s(2.5) + knob,
                       fill=T.ACCENT if self.on else "#7C8A9C")
        self.item, self.photo = blit_widget(self.s.canvas, pc, self.x,
                                            self.y, self.item,
                                            tag=getattr(self.s, "widget_tag",
                                                        "widget"),
                                            owner=self)

    def set(self, on):
        self.on = bool(on)
        self.draw()


# ============================================================ 页面级元素
def risk_tag(surf, x, y, level, anchor="w"):
    """风险标签，返回占用宽度。level: 0无 1低 2中 3高"""
    text, fg, bg = T.risk_style(level)
    f = F().tiny
    w = F().measure(text, f) + _s(18)
    h = _s(18)
    if anchor == "e":
        x -= w
    round_rect(surf.cv, x, y, x + w, y + h, h / 2, fill=bg)
    surf.cv.create_text(x + w / 2, y + h / 2, text=text, fill=fg, font=f)
    return w


def card(surf, x, y, w, h, fill=None, outline=None):
    round_rect(surf.cv, x, y, x + w, y + h, T.R_CARD,
               fill=fill or T.CARD, outline=outline or T.LINE)


def section_title(surf, x, y, text, right=None, right_x=None):
    """分段标题：青色竖条 + 标题 + 可选右侧说明（right_x 为右对齐基准线）"""
    cv = surf.cv
    round_rect(cv, x, y + S(3), x + S(4), y + S(17), S(2), fill=T.ACCENT)
    cv.create_text(x + S(14), y + S(10), text=text, fill=T.TEXT,
                   font=F().section, anchor="w")
    if right and right_x is not None:
        cv.create_text(right_x, y + S(10), text=right, fill=T.TEXT3,
                       font=F().caption, anchor="e")
    return S(28)


def _ellipsize(text, font, max_w):
    """按可用宽度截断文本，超出部分以省略号结尾（防止长文案溢出卡片）"""
    if not text:
        return text
    F_ = T.fonts()
    if F_.measure(text, font) <= max_w:
        return text
    while text and F_.measure(text + "…", font) > max_w:
        text = text[:-1]
    return (text + "…") if text else ""


# ============================================================ 指标卡
class Metric:
    """指标卡：标题 + 数值 + 单位 + 说明 + 折线 + 状态徽标

    尺寸与字号取自设计稿 .metric（padding 13px 15px，
    数值 31px / 单位 14px / 标题 11.5px / 说明 10.5px / 折线高 34px）。

    独立渲染：刷新时只重绘自身小图，无需整页重画。
    """

    def __init__(self, surf, x, y, w, h, label, value, unit, caption,
                 color=T.TEXT, values=None, ratio=None, state=None,
                 line_color=None):
        self.s = surf
        self.x = int(round(x))
        self.y = int(round(y))
        self.w = max(1, int(round(w)))
        self.h = max(1, int(round(h)))
        self.label, self.value, self.unit, self.caption = label, value, unit, caption
        self.color, self.values, self.ratio = color, values or [], ratio
        # 折线颜色可与数值颜色不同（设计稿中内存卡：数值白、折线灰）
        self.line_color = line_color or color
        self.state = state
        self.pc = PILCanvas(self.w, self.h, surf.bg)
        self.item = None
        self.photo = None
        self.draw()

    def set(self, value, values=None, color=None, caption=None,
            ratio=None, state=None, line_color=None):
        """更新指标卡；显示内容未变时跳过重绘（脏检查，P0-1 降本）。

        - values 是滑动历史序列：每次快组都会整表左移一位、尾追加新点。
          只有出现「非滑动」差异（新点变化）才算有效变化。
        - ratio 四舍五入到 1%（进度条约 200px，1% 仅 2px，观感无损）。
        返回是否实际重绘。
        """
        old = list(self.values)
        new = list(values) if values is not None else old
        hist_same = (len(new) == len(old)
                     and new[:-1] == old[1:] and new[-1:] == old[-1:])
        nr = None if ratio is None else round(float(ratio), 2)
        orr = None if self.ratio is None else round(float(self.ratio), 2)
        if (str(value) != str(self.value)
                or not hist_same
                or (color or self.color) != self.color
                or str(caption) != str(self.caption)
                or nr != orr
                or (tuple(state) if state is not None else None)
                    != (tuple(self.state) if self.state is not None else None)
                or (line_color or self.line_color) != self.line_color):
            return self._apply(value, values, color, caption, ratio, state,
                               line_color)
        return False

    def _apply(self, value, values, color, caption, ratio, state, line_color):
        self.value = value
        if values is not None:
            self.values = values
        if color:
            self.color = color
        if caption is not None:
            self.caption = caption
        self.ratio = ratio
        self.state = state
        if line_color:
            self.line_color = line_color
        self.draw()
        return True

    def draw(self):
        pc = self.pc
        pc.reset()
        F_ = T.fonts()
        w, h = self.w, self.h
        px = S(15)                      # .metric padding 13px 15px
        py = S(13)

        round_rect(pc, 0, 0, w, h, T.R_CARD, fill=T.CARD, outline=T.LINE)

        # 标题（11.5px，首行）
        pc.create_text(px, py + S(8), text=_ellipsize(self.label, F_.label, w - px * 2),
                       fill=T.TEXT2, font=F_.label, anchor="w")
        # 状态徽标（top 12px / right 14px，10.5px，padding 2px 8px）
        if self.state:
            text, fg, bg = self.state
            tw = F_.measure(text, F_.tiny) + S(16)
            round_rect(pc, w - S(14) - tw, S(12), w - S(14), S(30), S(9), fill=bg)
            pc.create_text(w - S(14) - tw / 2, S(21), text=text, fill=fg,
                           font=F_.tiny)
        # 数值（31px，margin-top 7px）+ 单位（14px，基线对齐）
        val_y = py + S(8) + S(7) + S(18)
        pc.create_text(px, val_y, text=self.value, fill=self.color,
                       font=F_.value_xl, anchor="w")
        vw = F_.measure(self.value, F_.value_xl)
        pc.create_text(px + vw + S(2), val_y + S(6), text=self.unit,
                       fill=T.TEXT2, font=F_.value_unit, anchor="w")
        # 底部图形高度：高卡（>200）折线自适应拉满剩余空间，小卡保持设计值
        gh = S(34)
        if len(self.values) >= 2 and h > S(200):
            gh = max(S(34), h - py - S(6) - (val_y + S(38)))
        gtop = h - py - (gh if len(self.values) >= 2 else S(6))
        # 说明（10.5px，margin-top 5px）：不越过底部图形顶
        cap_y = min(val_y + S(30), gtop - S(10))
        pc.create_text(px, cap_y,
                       text=_ellipsize(self.caption, F_.caption, w - px * 2),
                       fill=T.TEXT3, font=F_.caption, anchor="w")
        # 底部图形：折线（自适应高）或进度条
        if len(self.values) >= 2:
            sparkline(pc, px, h - py - gh, w - px * 2, gh,
                      self.values, self.line_color)
        elif self.ratio is not None:
            progress(pc, px, h - py - S(6), w - px * 2, S(6),
                     max(0.0, min(1.0, float(self.ratio))), self.line_color)

        self.item, self.photo = blit_widget(self.s.canvas, pc, self.x,
                                            self.y, self.item,
                                            tag=getattr(self.s, "widget_tag",
                                                        "widget"),
                                            owner=self)


# ============================================================ 日志面板
def log_panel(surf, x, y, w, h, lines):
    """执行日志面板（.log：等宽 11.5px、行高 1.75、凹陷底色）

    lines: (时间, 级别, 来源, 消息, 颜色)
    渲染对齐旧版样式：[HH:MM:SS] [级别] [来源] 消息 ——
    时间淡灰、级别与正文着级别色、来源灰蓝。
    """
    cv = surf.cv
    lh = S(23)
    round_rect(cv, x, y, x + w, y + h, T.R_CARD, fill=T.SUNKEN, outline=T.LINE)
    max_rows = max(1, int((h - S(20)) // lh))
    shown = lines[-max_rows:] if len(lines) > max_rows else lines
    lv_x = x + S(96)
    msg_x = x + S(168)
    ly = y + S(20)
    F_ = F()
    for item in shown:
        t, lv = item[0], item[1]
        src = item[2] if len(item) >= 5 else ""
        msg = item[3] if len(item) >= 5 else item[2]
        col = item[4] if len(item) >= 5 else T.TEXT2
        cv.create_text(x + S(16), ly, text=t, fill=T.TEXT3,
                       font=F_.log, anchor="w")
        cv.create_text(lv_x, ly, text=f"[{lv}]", fill=col,
                       font=F_.log, anchor="w")
        tx = msg_x
        if src:
            cv.create_text(msg_x, ly, text=f"[{src}]", fill=T.TEXT3,
                           font=F_.log, anchor="w")
            tx = msg_x + S(96)
        cv.create_text(tx, ly,
                       text=_ellipsize(msg, F_.log, x + w - tx - S(14)),
                       fill=col, font=F_.log, anchor="w")
        ly += lh


# ============================================================ 数据表
def data_table(surf, x, y, w, cols, rows, row_h=None, head_h=None):
    """cols: [(标题, 宽度, 对齐)]  rows: [[单元格文本, ...]]"""
    cv = surf.cv
    row_h = row_h or S(34)
    head_h = head_h or S(30)
    total_h = head_h + row_h * len(rows)
    round_rect(cv, x, y, x + w, y + total_h, T.R_CARD,
               fill=T.CARD, outline=T.LINE)
    cv.create_rectangle(x + 1, y + 1, x + w - 1, y + head_h - 1,
                        fill=T.SUNKEN)
    cx = x + S(16)
    for title, cw, align in cols:
        tx = cx if align == "w" else cx + cw
        cv.create_text(tx, y + head_h / 2, text=title, fill=T.TEXT3,
                       font=F().table_head, anchor=align)
        cx += cw
    for i, row in enumerate(rows):
        ry = y + head_h + i * row_h
        if i:
            cv.create_line(x + 1, ry, x + w - 1, ry, fill=T.LINE)
        cx = x + S(16)
        for j, cell in enumerate(row):
            _, cw, align = cols[j]
            tx = cx if align == "w" else cx + cw
            # ("pill", 文本, 级别) → 结果胶囊（成功/已跳过/失败）
            if isinstance(cell, tuple) and len(cell) == 3 and cell[0] == "pill":
                result_tag(surf, tx, ry + row_h / 2, cell[1],
                           anchor=align, level=cell[2])
                cx += cw
                continue
            font = F().num if align == "e" else F().table
            fill = T.TEXT if (j == 0 or align == "e") else T.TEXT2
            if isinstance(cell, tuple):            # (文本, 颜色)
                cell, fill = cell
            cv.create_text(tx, ry + row_h / 2, text=cell, fill=fill,
                           font=font, anchor=align)
            cx += cw
    return total_h


# ============================================================ 复选框
class Checkbox:
    """14×14 勾选框（.ck：1.5px 边框，圆角 3px，选中填充强调色）"""

    SIZE = 14

    def __init__(self, surf, x, y, on=False, on_toggle=None, data=None):
        self.s = surf
        self.x, self.y = int(round(x)), int(round(y))
        self.on = bool(on)
        self.on_toggle = on_toggle
        self.pc = PILCanvas(_s(self.SIZE), _s(self.SIZE), surf.bg)
        self.item = None
        self.photo = None
        self.draw()
        pad = _s(6)                     # 扩大点击热区
        surf.add(self.x - pad, self.y - pad, self.x + self.pc.w + pad,
                 self.y + self.pc.h + pad, on_click=self._click, data=data)

    def _click(self, _):
        self.on = not self.on
        self.draw()
        if self.on_toggle:
            self.on_toggle(self.on)

    def set(self, on):
        self.on = bool(on)
        self.draw()

    def draw(self):
        pc = self.pc
        pc.reset()
        s = _s(self.SIZE)
        if self.on:
            round_rect(pc, 0, 0, s, s, T.R_INPUT, fill=T.ACCENT)
            pc.create_line(s * 0.26, s * 0.52, s * 0.43, s * 0.70,
                           s * 0.76, s * 0.30,
                           fill=T.TEXT_DARK, width=1.7)
        else:
            round_rect(pc, 0.75, 0.75, s - 0.75, s - 0.75, T.R_INPUT,
                       fill=T.SUNKEN, outline=T.LINE2, width=1.5)
        self.item, self.photo = blit_widget(self.s.canvas, pc, self.x,
                                            self.y, self.item,
                                            tag=getattr(self.s, "widget_tag",
                                                        "widget"),
                                            owner=self)


# ============================================================ 其它页面元素
def tabs(surf, x, y, items, active=0, on_click=None, on_pick=None):
    """横向标签组（.tab：11.5px，padding 5px 12px，胶囊圆角）

    on_pick(索引) 在点击时回调。返回总高度。
    """
    cv = surf.cv
    F_ = T.fonts()
    h = S(29)
    cx = x
    for i, name in enumerate(items):
        tw = F_.measure(name, F_.tab) + S(24)
        on = (i == active)
        round_rect(cv, cx, y, cx + tw, y + h, h / 2,
                   fill=T.ACCENT_BG if on else T.CARD,
                   outline=T.ACCENT_DIM if on else T.LINE)
        cv.create_text(cx + tw / 2, y + h / 2, text=name,
                       fill=T.ACCENT if on else T.TEXT2, font=F_.tab)
        if on_pick:
            surf.add(cx, y, cx + tw, y + h,
                     on_click=lambda r, k=i: on_pick(k), data=f"tab{i}")
        cx += tw + S(6)
    return h


def result_tag(surf, x, y, name, anchor="w", level=None):
    """执行结果标签（成功 / 已跳过 / 失败），返回占用宽度

    level: 直接指定风险色级（0 成功 / 1 已跳过 / 2 失败），
           省略时按 name 经 theme.result_style 查表。
    """
    if level is not None:
        fg, bg = {
            0: (T.OK, T.OK_BG),
            1: (T.WARN, T.WARN_BG),
            2: (T.DANGER, T.DANGER_BG),
        }.get(level, (T.TEXT3, T.TAG_BG))
    else:
        fg, bg = T.result_style(name)
    f = F().tiny
    w = F().measure(name, f) + S(16)
    h = S(19)
    if anchor == "e":
        x -= w
    elif anchor == "center":
        x -= w / 2
    round_rect(surf.cv, x, y - h / 2, x + w, y + h / 2, h / 2, fill=bg)
    surf.cv.create_text(x + w / 2, y, text=name, fill=fg, font=f)
    return w


def info_card(surf, x, y, w, h, title, rows, max_rows=6):
    """分组信息卡（系统信息页）：标题 + key/value 行列表

    rows: [(标签, 值), ...]，值过长自动截断。
    """
    cv = surf.cv
    F_ = T.fonts()
    round_rect(cv, x, y, x + w, y + h, T.R_CARD, fill=T.CARD, outline=T.LINE)
    cv.create_text(x + S(16), y + S(22), text=title, fill=T.TEXT,
                   font=(F_.ui_family, -_s(12.5), "bold"), anchor="w")
    cv.create_line(x + S(16), y + S(40), x + w - S(16), y + S(40), fill=T.LINE)

    row_h = S(25)
    top = y + S(48)
    kx, vx = x + S(16), x + S(120)
    for i, (k, v) in enumerate(list(rows)[:max_rows]):
        ry = top + i * row_h
        cv.create_text(kx, ry, text=str(k), fill=T.TEXT3,
                       font=F_.label, anchor="w")
        cv.create_text(vx, ry,
                       text=_ellipsize(str(v), F_.label, w - S(120) - S(16)),
                       fill=T.TEXT2, font=F_.label, anchor="w")
    return h


def scanbar(surf, x, y, w, stats, h=None):
    """统计条（.scanbar：padding 15px 18px；大数字 27px、标签 11px、竖线分隔）

    stats = [(值, 标签, 是否强调色), ...]
    返回 (高度, 右侧可用起始 x) —— 按钮由调用方在其后创建。
    """
    cv = surf.cv
    F_ = T.fonts()
    h = h or S(78)
    round_rect(cv, x, y, x + w, y + h, T.R_CARD, fill=T.CARD, outline=T.LINE)
    cx = x + S(18)
    for i, (val, lb, accent) in enumerate(stats):
        if i:
            cv.create_line(cx, y + S(20), cx, y + h - S(20), fill=T.LINE)
            cx += S(22)
        cv.create_text(cx, y + S(31), text=str(val),
                       fill=T.ACCENT if accent else T.TEXT,
                       font=F_.scan_big, anchor="w")
        cv.create_text(cx, y + S(54), text=lb, fill=T.TEXT3,
                       font=F_.scan_label, anchor="w")
        # 块宽取 值/标签 的较宽者，防止长标签压到下一块
        bw = max(F_.measure(str(val), F_.scan_big),
                 F_.measure(str(lb), F_.scan_label))
        cx += bw + S(24)
    return h, cx + S(12)


# ------------------------------------------------------ 「加载中···」动画
# 说明文字画进 PIL 主图（覆盖层失败也必然可见）；主行「加载中···」用原生
# Tk 文字覆盖层，圆点动画每 230ms 只改文字、不触发整页重渲染 ——
# 加载/扫描长达数十秒，用整页重绘做动画会把主线程占满导致卡顿。
_DOTS_OV = {}          # widget_tag -> {"canvas","item","sub","dot"}
_DOTS_RUN = {"on": False}


def _tk_font(f):
    """PIL 字体元组（负号表像素字号）转 Tk Canvas 字体（正号像素字号）"""
    size = max(8, int(round(-f[1])))
    return (f[0], size, f[2]) if len(f) >= 3 else (f[0], size)


def loading_dots(surf, x, y, sub=""):
    """「加载中···」加载动画。

    - 主行「加载中···」与说明行都是 Tk 覆盖层文字：动画只改文字，不整页重绘；
    - 两行同时在 PIL 主图里画静态兜底：即使覆盖层失败也必然可见；
    - sub 可为 callable，动画循环每帧读取以展示动态状态文本。
    """
    cv = surf.cv
    F_ = T.fonts()
    canvas = getattr(surf, "canvas", None)
    app = getattr(surf, "app", None)
    tag = str(getattr(surf, "widget_tag", "widget"))
    sub_text = sub() if callable(sub) else sub
    ok = False
    # 录制替身（后台整页渲染线程）不能创建 Tk 覆盖层，也不能经
    # _dots_start 触达 root.after —— 走静态兜底，避免跨线程调用
    if canvas is not None and not hasattr(canvas, "_blit_recorder"):
        try:
            canvas.delete(tag + "_dots")
            item = canvas.create_text(x, y, text="加载中", fill=T.TEXT,
                                      font=_tk_font(F_.card_title), anchor="w",
                                      tags=(tag + "_dots", tag))
            subitem = canvas.create_text(x, y + S(34), text=sub_text,
                                         fill=T.TEXT3,
                                         font=_tk_font(F_.label), anchor="w",
                                         tags=(tag + "_dots", tag))
            _DOTS_OV[tag] = {"canvas": canvas, "item": item,
                             "subitem": subitem, "sub": sub, "dot": 0}
            if app is not None:
                _dots_start(app)
            ok = True
        except Exception:
            ok = False
    if not ok:
        # 覆盖层失败：静态兜底，加载态仍可见
        cv.create_text(x, y, text="加载中···", fill=T.TEXT,
                       font=F_.card_title, anchor="w")
        if sub_text:
            cv.create_text(x, y + S(34), text=sub_text, fill=T.TEXT3,
                           font=F_.label, anchor="w")
    return S(58)


def loading_kill(surf):
    """结束加载态：注销本页覆盖层（图元本身已随重绘被删）"""
    tag = getattr(surf, "widget_tag", None)
    if tag:
        _DOTS_OV.pop(str(tag), None)


def _dots_start(app):
    if _DOTS_RUN["on"]:
        return
    _DOTS_RUN["on"] = True
    try:
        app.root.after(230, lambda: _dots_loop(app))
    except Exception:
        _DOTS_RUN["on"] = False


def _dots_loop(app):
    """全局 230ms 圆点循环：只动画当前页覆盖层文字，异常自愈续跑"""
    pid = getattr(app, "current", None)
    key = f"pg_{pid}" if pid else None
    entry = _DOTS_OV.get(key)
    try:
        canvas = entry["canvas"] if entry else None
        if canvas is not None and canvas.winfo_exists():
            entry["dot"] = (entry["dot"] + 1) % 4
            canvas.itemconfigure(entry["item"],
                                 text="加载中" + "·" * entry["dot"])
            sub = entry["sub"]
            if callable(sub):
                canvas.itemconfigure(entry["subitem"], text=(sub() or ""))
        elif key:
            _DOTS_OV.pop(key, None)
    except Exception:
        _DOTS_OV.pop(key, None)
    try:
        app.root.after(230, lambda: _dots_loop(app))
    except Exception:
        _DOTS_RUN["on"] = False


def opt_card(surf, x, y, w, h, name, desc, risk=None, actions=(),
             switch=None, on_action=None, on_switch=None, key=None,
             check=None, on_check=None):
    """优化项卡片（.opt：padding 12px 14px）

    结构：名称行（右上为开关或风险标签）+ 描述（折行，最多 2 行）+ 按钮组
    actions: [(文案, kind), ...]；点击回调 on_action(key, 文案)
    switch:  True/False 时绘制开关（表示该项"是否已优化"），None 则不绘制
    check:   True/False 时在名称左侧绘制勾选框（一键优化页的清单形态）
    """
    cv = surf.cv
    F_ = T.fonts()
    round_rect(cv, x, y, x + w, y + h, T.R_CARD, fill=T.CARD, outline=T.LINE)
    px = x + S(14)
    py = y + S(12)

    tx = px
    if check is not None:
        Checkbox(surf, px, py + S(2), on=bool(check),
                 on_toggle=(lambda v: on_check(key, v)) if on_check else None,
                 data=("chk", key))
        tx = px + _s(24)                # ck 14 + gap 10
    cv.create_text(tx, py + S(9), text=name, fill=T.TEXT,
                   font=(F_.ui_family, -_s(12.5), "bold"), anchor="w")
    if switch is not None:
        Switch(surf, x + w - S(14) - _s(38), py,
               on=bool(switch),
               on_toggle=(lambda v: on_switch(key, v)) if on_switch else None)
    elif risk is not None:
        risk_tag(surf, x + w - S(14), py + S(1), risk, anchor="e")

    _wrap_text(cv, px, py + S(29), desc, F_.caption, T.TEXT3,
               w - S(28), S(17), max_lines=2)

    by = y + h - S(12) - S(25)
    bx = px
    for label, kind in actions:
        bw = btn_width(label, small=True)
        Btn(surf, bx, by, bw, S(25), label, kind=kind, small=True,
            pill=True, on_click=lambda l=label, k=key: on_action and on_action(k, l))
        bx += bw + S(7)
    if switch is not None and risk is not None:
        risk_tag(surf, x + w - S(14), by + S(3), risk, anchor="e")
    return h


def _wrap_text(cv, x, y, text, font, fill, max_w, line_h, max_lines=2):
    """按像素宽度折行的文本块"""
    F_ = T.fonts()
    lines, cur = [], ""
    for ch in str(text):
        if F_.measure(cur + ch, font) > max_w:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and sum(len(s) for s in lines) < len(str(text)):
        while lines and F_.measure(lines[-1] + "…", font) > max_w:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    for i, ln in enumerate(lines):
        cv.create_text(x, y + i * line_h, text=ln, fill=fill, font=font,
                       anchor="w")
    return len(lines) * line_h
