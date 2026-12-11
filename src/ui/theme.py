# -*- coding: utf-8 -*-
"""设计令牌层 —— 与 ui-design/index.html 的 CSS 变量逐值对应

改配色只改这里。tkinter 侧不允许出现硬编码色值，一律引用本模块常量。

## 关于缩放
设计以 96 DPI（系统 100% 缩放）为基准，代码里所有尺寸都是「设计像素」。
运行期由 init_scale() 读取系统 DPI 得到 SCALE，绘制时用 S() 换算为物理像素。
若不换算，界面在高 DPI 屏上会整体偏小、且文字发虚。

## 字号
字号值严格取自设计稿 CSS（如 .metric .val 为 31px、
.topbar h1 为 15.5px），不要凭观感微调 —— 曾因整体调小约 1px
导致与设计稿观感不一致。
"""
import tkinter.font as tkfont

from . import render

# ---------------------------------------------------------------- 缩放
SCALE = 1.0


def _s(v):
    return int(round(v * SCALE))


def S(v):
    """设计像素 -> 物理像素"""
    return v * SCALE


# ---------------------------------------------------------------- 颜色
# 层级底色：从最深到最浅，共 4 层
BASE = "#0A0E14"      # 窗口最底
MAIN = "#0F141B"      # 内容区
CARD = "#151C26"      # 卡片
HOVER = "#1A2330"     # 悬停
SUNKEN = "#0C1118"    # 凹陷区（日志 / 表头）

LINE = "#232D3B"      # 常规边框
LINE2 = "#2F3B4D"     # 强调边框
LINE3 = "#3C4A5E"     # 悬停边框

# 强调色
ACCENT = "#22D3EE"    # 主强调：青
ACCENT_HI = "#3DDDF2"
ACCENT_DIM = "#0E7490"
ACCENT_BG = "#12212B"  # 选中项背景
OK = "#34D399"
WARN = "#FBBF24"
DANGER = "#F87171"
INFO = "#60A5FA"

# 状态底色
OK_BG = "#0E2E25"
WARN_BG = "#332A10"
WARN_BG2 = "#33270F"
DANGER_BG = "#3A1D1F"
DANGER_BG2 = "#1C1416"
INFO_BG = "#12283F"
TAG_BG = "#1E2A38"
BADGE_ON_BG = "#0B3A45"
RISK1_BG = "#2A2A12"
RISK1_FG = "#D9C86A"
SCROLL_THUMB = "#26313F"

# 文本层级
TEXT = "#E6EDF3"
TEXT2 = "#8B98A8"
TEXT3 = "#5A6675"
TEXT_DARK = "#04222B"   # 主按钮上的深色文字
LOG_INFO = "#7F8C9E"

# ---------------------------------------------------------------- 间距 / 尺寸
# 初始值是设计像素；init_scale() 会就地换算为物理像素
R_CARD = 10             # 卡片圆角
R_BTN = 6               # 按钮圆角
R_INPUT = 3             # 复选框圆角
R_PILL = 999

GAP = 14                # 网格间距
PAD_PAGE = 20           # 内容区左右内边距
PAD_TOP = 16            # 内容区顶部内边距
SIDEBAR_W = 208
TITLEBAR_H = 34         # 窗口标题栏（含红黄绿点与窗口按钮）
TOPBAR_H = 58           # 页顶栏（页面标题 + 操作按钮）
CARD_PAD_X = 16         # 卡片左右内边距
CARD_PAD_Y = 14         # 卡片上下内边距


def init_scale(root):
    """按系统 DPI 计算缩放因子

    必须在创建 Tk() 之后、任何绘制之前调用。
    """
    global SCALE, R_CARD, R_BTN, R_INPUT, GAP, PAD_PAGE, PAD_TOP
    global SIDEBAR_W, TITLEBAR_H, TOPBAR_H, CARD_PAD_X, CARD_PAD_Y
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:
        dpi = 96.0
    SCALE = max(1.0, round(dpi / 96.0, 3))
    R_CARD = _s(10)
    R_BTN = _s(6)
    R_INPUT = _s(3)
    GAP = _s(14)
    PAD_PAGE = _s(20)
    PAD_TOP = _s(16)
    SIDEBAR_W = _s(208)
    TITLEBAR_H = _s(34)
    TOPBAR_H = _s(58)
    CARD_PAD_X = _s(16)
    CARD_PAD_Y = _s(14)
    return SCALE


# ---------------------------------------------------------------- 字体
class Fonts:
    """延迟初始化：tkinter 字体必须在 Tk() 之后创建

    字号一律用**负数（像素单位）并按 SCALE 换算**，
    使字形栅格化直接落在物理像素上。字号取值见设计稿 CSS 注释。
    """

    def __init__(self):
        fams = set(tkfont.families())
        self.ui_family = ("Microsoft YaHei UI" if "Microsoft YaHei UI" in fams
                          else "Microsoft YaHei")
        self.mono_family = "Consolas" if "Consolas" in fams else "Courier New"

        def u(n, w=None):
            f = (self.ui_family, -max(8, _s(n)))
            return f + (w,) if w else f

        def m(n, w=None):
            f = (self.mono_family, -max(8, _s(n)))
            return f + (w,) if w else f

        # 侧栏
        self.brand = u(14, "bold")            # .brand .n
        self.brand_sub = u(10)                # .brand .v
        self.nav = u(12.5)                    # .nav
        self.nav_on = u(12.5, "bold")
        self.navgroup = u(11.5, "bold")        # .navgroup
        self.foot = u(10.5)                   # .side .foot
        # 顶栏
        self.h1 = u(15.5, "bold")             # .topbar h1
        self.sub = u(11)                      # .topbar .sub
        # 分节标题
        self.section = u(12.5, "bold")        # .sectitle
        self.section_r = u(11)                # .sectitle .r
        # 卡片
        self.card_title = u(13, "bold")       # .card h2
        self.label = u(11.5)                  # .metric .lb / .row .k
        self.caption = u(10.5)                # .metric .cap
        self.note = u(10.5)                   # .note
        self.tiny = u(10)                     # .risk / .tag / .badge
        # 按钮
        self.btn = u(12)                      # .btn
        self.btn_primary = u(12, "bold")
        self.btn_sm = u(11.5)                 # .btn.sm
        # 数值
        self.value_xl = m(31, "bold")         # .metric .val
        self.value_unit = u(14, "bold")       # .metric .val .u
        self.num = m(11.5)                    # .row .v / 表格数字
        self.num_bold = m(11.5, "bold")
        # 其它
        self.log = m(11.5)                    # .log
        self.table = u(12)                    # table
        self.table_head = u(11)               # thead th
        self.tab = u(11.5)                    # .tab
        self.scan_big = m(27, "bold")         # .scanbar .big
        self.scan_label = u(11)               # .scanbar .lb

    def measure(self, text, font):
        # 走 PIL 测量，任意线程可用（后台渲染线程调 Tk 会抛
        # 「main thread is not in main loop」）
        return render.measure_text(text, font[0], font[1],
                                   font[2] == "bold" if len(font) > 2 else False)


_fonts = None


def fonts():
    """全局字体表（首次调用时初始化）"""
    global _fonts
    if _fonts is None:
        _fonts = Fonts()
    return _fonts


# ---------------------------------------------------------------- 风险等级
RISK_LEVELS = [
    ("无风险", OK, OK_BG),
    ("低风险", RISK1_FG, RISK1_BG),
    ("中风险", WARN, WARN_BG2),
    ("高风险", DANGER, DANGER_BG),
]

# 执行结果三态（成功 / 已跳过 / 失败）
RESULT_LEVELS = {
    "成功": (OK, OK_BG),
    "已跳过": (RISK1_FG, RISK1_BG),
    "失败": (DANGER, DANGER_BG),
}


def risk_style(level: int):
    """风险等级 0..3 -> (文案, 前景色, 背景色)"""
    level = max(0, min(3, int(level)))
    return RISK_LEVELS[level]


def result_style(name: str):
    """执行结果 -> (前景色, 背景色)"""
    return RESULT_LEVELS.get(name, (TEXT2, TAG_BG))
