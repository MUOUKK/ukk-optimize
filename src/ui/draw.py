# -*- coding: utf-8 -*-
"""绘制层：圆角矩形、矢量图标、绘制表面

## 渲染路径

绘制接口 `Surface.cv` 是 `render.PILCanvas`（与 tkinter Canvas 接口兼容，
内部以 3 倍超采样渲染，边缘抗锯齿）；贴图接口 `Surface.canvas` 是真实的
tkinter Canvas。既有绘制调用形如 `cv.create_text(...)`，迁移到 PIL 后无需改写。

## 交互

交互元素在绘制时登记为「区域」，由 Surface 统一做命中判定与事件分发。
命中判定基于逻辑坐标，与渲染方式无关。
"""
import math
import os

from PIL import Image

from . import theme as T
from .render import SS, PILCanvas

# 应用图标（AI 生成：深蓝圆角底 + 青色 U/上升箭头）
_ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "assets", "icon.jpg")

# ============================================================ 基础图元


def round_rect(cv, x1, y1, x2, y2, r, fill=None, outline=None, width=1, tags=None):
    """精确圆角矩形：直边保持笔直，仅四角为圆弧。

    圆弧按角度采样成折线（PIL 无原生圆角）。采样段数随半径调整 ——
    半径越大越需细分，否则弧面会呈阶梯状。
    """
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    r = min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0)

    kw = {}
    if fill:
        kw["fill"] = fill
    if outline:
        kw["outline"] = outline
        kw["width"] = width
    else:
        kw["outline"] = ""

    if r <= 0.5:
        return cv.create_rectangle(x1, y1, x2, y2, **kw)

    steps = max(6, min(20, int(round(r * 1.6))))
    pts = []
    # 顺时针：右上 → 右下 → 左下 → 左上，每段覆盖 90°
    for cx, cy, a0 in ((x2 - r, y1 + r, -90.0), (x2 - r, y2 - r, 0.0),
                       (x1 + r, y2 - r, 90.0), (x1 + r, y1 + r, 180.0)):
        for i in range(steps + 1):
            a = math.radians(a0 + 90.0 * i / steps)
            pts.append(cx + r * math.cos(a))
            pts.append(cy + r * math.sin(a))
    return cv.create_polygon(pts, smooth=False, **kw)


def pill(cv, cx, cy, text, fg, bg, font, pad_x=8, pad_y=2, tags=None):
    """胶囊标签（居中于 cx,cy）"""
    w = T.fonts().measure(text, font) + pad_x * 2
    h = abs(font[1]) + pad_y * 2 + 4
    round_rect(cv, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2,
               h / 2, fill=bg)
    cv.create_text(cx, cy, text=text, fill=fg, font=font)
    return w, h


def sparkline(cv, x, y, w, h, values, color, tags=None):
    """迷你折线：values 为 0..1 的序列"""
    if len(values) < 2:
        return
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        pts += [x + w * i / (n - 1), y + h - v * h]
    cv.create_line(*pts, fill=color, width=1.6, smooth=True)


def progress(cv, x, y, w, h, ratio, color=None, tags=None):
    """细长圆角进度条"""
    ratio = max(0.0, min(1.0, ratio))
    round_rect(cv, x, y, x + w, y + h, h / 2, fill=T.SUNKEN)
    if ratio > 0.001:
        fw = max(h, w * ratio)
        round_rect(cv, x, y, x + fw, y + h, h / 2, fill=color or T.ACCENT)


# ============================================================ 矢量图标
# 每个图标在 14x14 网格内定义；tkinter 里不能用 emoji（会被系统强制着色）
_ICONS = {
    # 名称: [(类型, 坐标...)]  L=折线 LP=平滑折线 A=圆弧 O=椭圆 R=圆角矩形
    "gauge":  [("A", 2.2, 4.4, 11.8, 15.2, 30, 120), ("L", (7, 10.4), (9.7, 6.3))],
    "bolt":   [("L", (7.9, 1.1), (3.3, 7.7), (6.4, 7.7), (5.8, 12.9),
                    (10.7, 6.1), (7.6, 6.1), (7.9, 1.1))],
    "trash":  [("L", (2.5, 3.8), (11.5, 3.8)),
               ("L", (5.5, 3.8), (5.5, 2.2), (8.5, 2.2), (8.5, 3.8)),
               ("L", (4.2, 3.8), (4.8, 11.9), (9.2, 11.9), (9.8, 3.8))],
    "tune":   [("L", (2.3, 4.5), (11.7, 4.5)), ("L", (2.3, 9.5), (11.7, 9.5)),
               ("O", 3.95, 3.15, 6.65, 5.85), ("O", 7.65, 8.15, 10.35, 10.85)],
    "power":  [("L", (7, 1.5), (7, 6.4)),
               ("A", 2.2, 2.2, 11.8, 11.8, 200, 140)],
    "gear":   [("O", 4.85, 4.85, 9.15, 9.15),
               ("L", (7, 1.4), (7, 3.1)), ("L", (7, 10.9), (7, 12.6)),
               ("L", (1.4, 7), (3.1, 7)), ("L", (10.9, 7), (12.6, 7)),
               ("L", (3, 3), (4.2, 4.2)), ("L", (9.8, 9.8), (11, 11)),
               ("L", (11, 3), (9.8, 4.2)), ("L", (4.2, 9.8), (3, 11))],
    "globe":  [("O", 1.8, 1.8, 12.2, 12.2), ("L", (1.8, 7), (12.2, 7)),
               ("L", (7, 1.8), (7, 12.2)),
               ("L", (7, 1.8), (5.2, 5), (5.2, 9), (7, 12.2)),
               ("L", (7, 1.8), (8.8, 5), (8.8, 9), (7, 12.2))],
    "shield": [("LP", (7, 1.4), (12, 3.3), (12, 7.4), (10.4, 10.2), (7, 13.3),
                     (3.6, 10.2), (2, 7.4), (2, 3.3), (7, 1.4)),
               ("L", (5.2, 6.9), (6.5, 8.2), (8.9, 5.8))],
    "chip":   [("R", 3.2, 3.2, 10.8, 10.8, 1.3),
               ("L", (5.6, 1.4), (5.6, 3.2)), ("L", (8.4, 1.4), (8.4, 3.2)),
               ("L", (5.6, 10.8), (5.6, 12.6)), ("L", (8.4, 10.8), (8.4, 12.6)),
               ("L", (1.4, 5.6), (3.2, 5.6)), ("L", (1.4, 8.4), (3.2, 8.4)),
               ("L", (10.8, 5.6), (12.6, 5.6)), ("L", (10.8, 8.4), (12.6, 8.4))],
    "db":     [("O", 2.4, 1.5, 11.6, 5.3),
               ("L", (2.4, 3.4), (2.4, 10.6)),
               ("L", (11.6, 3.4), (11.6, 10.6)),
               ("A", 2.4, 8.7, 11.6, 12.5, 0, 180)],
    "kbd":    [("R", 1.3, 4.1, 12.7, 10.5, 1.3),
               ("L", (3.5, 6.4), (3.52, 6.4)), ("L", (5.5, 6.4), (5.52, 6.4)),
               ("L", (7.5, 6.4), (7.52, 6.4)), ("L", (9.5, 6.4), (9.52, 6.4)),
               ("L", (4.4, 8.5), (9.6, 8.5))],
    "monitor": [("R", 1.6, 2.4, 12.4, 9.8, 1.3),
                ("L", (5.2, 12.1), (8.8, 12.1)), ("L", (7, 9.8), (7, 12.1))],
    "activity": [("L", (1.4, 7), (4.0, 7), (5.8, 3.2), (7.6, 10.8),
                  (9.4, 7), (12.6, 7))],
    "shred":  [("L", (2.2, 2.4), (11.8, 2.4), (11.8, 6.4), (2.2, 11.6),
                (2.2, 2.4)), ("L", (2.2, 6.4), (11.8, 11.6))],
    "menu":   [("L", (2.4, 3.6), (11.8, 3.6)), ("L", (2.4, 7), (11.8, 7)),
               ("L", (2.4, 10.4), (11.8, 10.4)), ("O", 10.6, 1.6, 12.8, 3.8)],
    "appx":   [("R", 2.2, 2.2, 11.8, 11.8, 2.5),
               ("L", (4.4, 7), (9.6, 7))],
    "check":  [("L", (3, 7.4), (6, 10.4), (11, 4))],
    "refresh": [("A", 2, 2, 12, 12, 40, 280),
                ("L", (10.6, 2.2), (10.9, 5.4), (7.8, 5.0))],
    "download": [("L", (7, 1.6), (7, 9)), ("L", (3.8, 6), (7, 9.2), (10.2, 6)),
                 ("L", (2.2, 12.2), (11.8, 12.2))],
    "folder": [("L", (1.6, 11.4), (1.6, 3), (5.4, 3), (6.6, 4.8),
                    (12.4, 4.8), (12.4, 11.4), (1.6, 11.4))],
    "info":   [("O", 2, 2, 12, 12), ("L", (7, 6.4), (7, 10.2)),
               ("L", (7, 4.1), (7.02, 4.1))],
    # 窗口控制
    "win_min": [("L", (3, 7), (11, 7))],
    "win_max": [("R", 3, 3, 11, 11, 1)],
    "win_restore": [("L", (4.5, 2.5), (11.5, 2.5), (11.5, 9.5)),
                    ("R", 2.5, 4.5, 9.5, 11.5, 1)],
    "win_close": [("L", (3.5, 3.5), (10.5, 10.5)),
                  ("L", (10.5, 3.5), (3.5, 10.5))],
}


def icon(cv, name, x, y, size, color, width=1.5, tags=None):
    """在 (x,y) 处绘制 size×size 的描边图标"""
    s = size / 14.0
    for spec in _ICONS.get(name, []):
        kind = spec[0]
        if kind in ("L", "LP"):
            flat = []
            for p in spec[1:]:
                flat += [x + p[0] * s, y + p[1] * s]
            cv.create_line(*flat, fill=color, width=width,
                           smooth=(kind == "LP"))
        elif kind == "O":
            _, a, b, c, d = spec
            cv.create_oval(x + a * s, y + b * s, x + c * s, y + d * s,
                           outline=color, width=width)
        elif kind == "R":
            _, a, b, c, d, r = spec
            round_rect(cv, x + a * s, y + b * s, x + c * s, y + d * s,
                       r * s, outline=color, width=width)
        elif kind == "A":
            _, a, b, c, d, st, ext = spec[:7]
            cv.create_arc(x + a * s, y + b * s, x + c * s, y + d * s,
                          start=st, extent=ext, style="arc",
                          outline=color, width=width)


# ============================================================ 应用图标


def _remove_white(img):
    """去掉图标的白色底，保留圆角底座内的图案（软阈值抗锯齿）。

    图标是 JPG（无透明通道），四角及边缘为纯白；深蓝底座 + 青色图案
    均非白色，故按与白色的距离生成 alpha，使白底变透明。在小尺寸
    （26~64px）上逐像素处理代价可忽略。
    """
    img = img.convert("RGBA")
    w, h = img.size
    rgb = img.convert("RGB")
    pr = rgb.load()
    pa = img.load()
    for y in range(h):
        for x in range(w):
            r, g, b = pr[x, y]
            m = min(r, g, b)
            if m >= 245:
                a = 0
            elif m >= 225:
                a = int((245 - m) * (255.0 / 20.0))   # 边缘渐变
            else:
                a = 255
            r, g, b, _ = pa[x, y]
            pa[x, y] = (r, g, b, a)
    return img


def app_icon_image(size):
    """加载应用图标并缩放到 size×size（物理像素），返回 RGBA PIL 图像。

    失败时返回 None，调用方静默回落为原有自绘标记。
    """
    try:
        img = Image.open(_ICON_PATH).convert("RGBA")
    except Exception:
        return None
    size = max(1, int(size))
    img = img.resize((size, size), Image.LANCZOS)
    return _remove_white(img)


def app_icon_photo(size):
    """应用图标 -> tkinter PhotoImage（用于任务栏/窗口图标）"""
    img = app_icon_image(size)
    if img is None:
        return None
    from PIL import ImageTk
    return ImageTk.PhotoImage(img)


# ============================================================ 绘制表面
class Region:
    """一个可点击区域（逻辑坐标）"""

    def __init__(self, x1, y1, x2, y2, on_click=None, on_hover=None, data=None,
                 cursor="hand2"):
        self.box = (x1, y1, x2, y2)
        self.on_click = on_click
        self.on_hover = on_hover
        self.data = data
        self.cursor = cursor
        self.hovered = False

    def hit(self, x, y):
        x1, y1, x2, y2 = self.box
        return x1 <= x <= x2 and y1 <= y <= y2


class Surface:
    """绘制表面：PIL 渲染 + 贴图 + 区域命中/悬停/点击分发

    用法：
        s.begin(w, h)        # 准备画布（清空）
        ... s.cv.create_text(...) ...   # 用 PILCanvas 绘制
        ... s.add(...) ...              # 登记交互区域
        s.blit()             # 缩放并贴到 tkinter Canvas
    """

    def __init__(self, canvas, bg):
        self.canvas = canvas        # tkinter Canvas（显示）
        self.bg = bg
        self.pc = None              # PILCanvas（绘制）
        self.cv = None              # 绘制接口（与 tkinter Canvas 兼容）
        self.regions = []
        self._photo = None          # 保持引用，防止被回收
        self._hover = None
        self._down = None
        self._down_pos = None       # 按下时的坐标（用于识别同一次点击）
        self._attached = False

    # -------------------------------------------------- 绘制
    def begin(self, w, h, widget_tag=None):
        """准备画布；尺寸变化时重建

        widget_tag：本页组件小图的分组 tag（页面切换缓存用）。
        """
        w, h = max(1, int(w)), max(1, int(h))
        if self.pc is None:
            self.pc = PILCanvas(w, h, self.bg)
        else:
            self.pc.resize(w, h)
            self.pc.reset()
        self.cv = self.pc
        self.widget_tag = widget_tag or "widget"
        # 本轮实例化的组件登记表：后台渲染时由 shell 的 apply 连同视图缓存
        # 一起保活（组件自持 PhotoImage，组件被回收则图会空白）
        self.widgets = []
        return self.pc

    def blit(self, crop_h=None, quality="hi"):
        """把画布内容贴到 tkinter Canvas

        主图标记为 tag `page` 并置于底层，组件小图（tag `widget`）叠在其上 ——
        这样主图重绘不会连带删掉组件，组件也无需每次重建。
        quality: 传给 to_photo（"hi"=LANCZOS 锐利，"fast"=BILINEAR）。
        """
        if self.pc is None:
            return
        self.canvas.delete("page")
        self._photo = self.pc.to_photo(crop_h, quality)
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw",
                                 tags="page")
        self.canvas.tag_lower("page")

    # ---------------------------------------------- 视图缓存（页面切换提速）
    def import_view(self, view):
        """直接贴缓存视图（组件小图已按页留存在画布上），返回是否成功。"""
        if not view or view.get("photo") is None:
            return False
        self.canvas.delete("page")
        self._photo = view["photo"]
        self.regions = list(view["regions"])
        self.widget_tag = view.get("widget_tag", "widget")
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw",
                                 tags="page")
        self.canvas.tag_lower("page")
        try:
            self.canvas.itemconfigure(self.widget_tag, state="normal")
        except Exception:
            pass
        return True

    # -------------------------------------------------- 区域
    def add(self, x1, y1, x2, y2, on_click=None, on_hover=None, data=None,
            cursor="hand2"):
        r = (Region(x1, y1, x2, y2, on_click, on_hover, data, cursor)
             if (on_click or on_hover) else None)
        if r:
            self.regions.append(r)
        return r

    def clear(self):
        """清除交互区域列表（绘制前调用）

        **不要**在此重置 _hover / _down / _down_pos —— 它们是跨绘制的
        会话状态。若随绘制一起清空，按下与抬起之间只要发生过一次重绘
        （例如悬停高亮触发重绘），这次点击就会丢失。
        """
        self.regions.clear()

    def _find(self, x, y):
        for r in reversed(self.regions):     # 后绘制的在上层
            if r.hit(x, y):
                return r
        return None

    def attach(self):
        if self._attached:
            return
        self._attached = True
        # 一律使用 add="+"：tkinter 的 bind 默认会**替换**同类型绑定。
        # 曾因顺序问题导致本类的 Button-1 / ButtonRelease-1 被外壳的
        # 窗口拖动绑定覆盖，表现为"点击完全没有反应"（Motion 因无竞争者而正常）。
        self.canvas.bind("<Motion>", self._on_motion, add="+")
        self.canvas.bind("<Button-1>", self._on_down, add="+")
        self.canvas.bind("<ButtonRelease-1>", self._on_up, add="+")
        self.canvas.bind("<Leave>", lambda e: self._set_hover(None), add="+")

    def _set_hover(self, r):
        if r is self._hover:
            return
        if self._hover and self._hover.on_hover:
            self._hover.on_hover(self._hover, False)
        self._hover = r
        if r and r.on_hover:
            r.on_hover(r, True)
        try:
            self.canvas.configure(cursor=r.cursor if r else "")
        except Exception:
            pass

    def _on_motion(self, e):
        self._set_hover(self._find(e.x, e.y))

    def _on_down(self, e):
        r = self._find(e.x, e.y)
        self._down = r
        self._down_pos = (e.x, e.y)
        if r and r.on_hover:
            r.on_hover(r, True, True)

    def _on_up(self, e):
        r = self._find(e.x, e.y)
        # 用**位置容差**判定"同一次点击"，而不是比较区域对象身份 ——
        # 悬停会触发重绘并重建区域列表，若按 `r is self._down` 比较，
        # 按下与抬起之间只要发生过一次重绘，点击就会被整个丢弃。
        same = False
        if self._down_pos is not None:
            same = (abs(e.x - self._down_pos[0]) <= 4
                    and abs(e.y - self._down_pos[1]) <= 4)
        if r and r.on_click and same:
            r.on_click(r)
        if r and r.on_hover:
            r.on_hover(r, r is self._hover)
        self._down = None
        self._down_pos = None


def pil_to_photo(img):
    """PIL Image → PhotoImage（主线程专用；供后台渲染结果贴图回放）"""
    from PIL import ImageTk
    return ImageTk.PhotoImage(img)


class _RecordingCanvas:
    """Tk Canvas 操作的录制替身：后台线程整页渲染时不触碰 Tk。

    组件贴图经 blit_widget 识别 `_blit_recorder`，把操作追加到 ops，
    由主线程 _apply_render 统一回放（创建 PhotoImage + create_image）。
    """

    def __init__(self):
        self.ops = []

    def _record(self, op):
        self.ops.append(op)

    @property
    def _blit_recorder(self):
        return self._record

    # 以下仅为接口兼容：后台渲染路径不应触达这些方法
    def delete(self, *a, **k):
        pass

    def itemconfigure(self, *a, **k):
        pass

    def configure(self, *a, **k):
        pass

    def tag_lower(self, *a, **k):
        pass

    def create_image(self, *a, **k):
        return None


class VirtualSurface:
    """虚拟绘制表面（后台线程整页渲染专用）：页面/组件依赖的最小接口。

    与 Surface 的关键差异：canvas 是录制替身（不触碰 Tk），因此
    pages/*.py 的 draw(surf, ...) 与 components 的组件实例化代码
    无需任何改动即可在后台线程完整执行。
    """

    def __init__(self, app, bg):
        self.app = app
        self.bg = bg
        self.canvas = _RecordingCanvas()
        self.pc = None
        self.cv = None
        self.regions = []
        self.widget_tag = "widget"

    def begin(self, w, h, widget_tag=None):
        w, h = max(1, int(w)), max(1, int(h))
        if self.pc is None:
            self.pc = PILCanvas(w, h, self.bg)
        else:
            self.pc.resize(w, h)
            self.pc.reset()
        self.cv = self.pc
        self.widget_tag = widget_tag or "widget"
        self.canvas.ops = []            # 每轮高度估算独立录制
        self.widgets = []               # 组件登记（apply 时随缓存保活）
        return self.pc

    def clear(self):
        self.regions.clear()

    def add(self, x1, y1, x2, y2, on_click=None, on_hover=None, data=None,
            cursor="hand2"):
        r = (Region(x1, y1, x2, y2, on_click, on_hover, data, cursor)
             if (on_click or on_hover) else None)
        if r:
            self.regions.append(r)
        return r


def blit_widget(canvas, pil_canvas, x, y, item=None, tag="widget", owner=None):
    """把一个独立渲染的小图贴到 tkinter Canvas 的 (x,y) 处。

    返回 (item_id, photo)。组件（按钮/开关/指标卡）用它实现局部重绘 ——
    PIL 无法按 tag 删除图元，故改为各自渲染小图再更新。

    tag：页面级分组（如 `pg_dash`）—— 页面切换缓存时整组隐藏/显示，
    而不是删除重建（否则切回的页面会缺按钮与指标卡）。

    owner：组件自身引用。后台渲染（P1-3）时 canvas 是录制替身，
    只记 (owner, x, y, PIL 小图, tag)；主线程回放时创建 PhotoImage、
    生成真实 item，并把两者写回 owner.item / owner.photo。

    注意：photo 必须保活（ImageTk.PhotoImage 被回收后画布会变空白）。
    组件的 photo 由 owner 自持；无自持引用的图（owner=None）登记到
    canvas._kept_photos[item]，被新图替换覆盖回收，不再随刷新无限累积。
    """
    # 保活：把组件登记到所属表面的 widgets 保活链。交互组件（按钮/开关/
    # 复选框）还会经 surf.add 写入 regions，但纯展示组件（指标卡）不注册
    # 交互区域，若无自持引用，渲染结束后即被回收 → 其自持的 PhotoImage
    # 随之删除 → 画布该处变空白。这里统一登记，避免仅指标卡一类静默丢失。
    if owner is not None:
        s = getattr(owner, "s", None)
        if s is not None and hasattr(s, "widgets"):
            try:
                if owner not in s.widgets:
                    s.widgets.append(owner)
            except Exception:
                pass

    rec = getattr(canvas, "_blit_recorder", None)
    if callable(rec):
        # 后台渲染线程：只录制，不触碰 Tk
        rec((owner, x, y, pil_canvas.to_pil(), tag))
        return None, None
    photo = pil_canvas.to_photo()
    if item is not None:
        try:
            canvas.itemconfigure(item, image=photo)
            return item, photo
        except Exception:
            pass
    try:
        item = canvas.create_image(x, y, image=photo, anchor="nw", tags=tag)
        if owner is None:
            kept = getattr(canvas, "_kept_photos", None)
            if kept is None:
                kept = canvas._kept_photos = {}
            kept[item] = photo
        return item, photo
    except Exception:
        # 组件所属画布已被销毁（如弹层关闭后残留的悬停重绘），静默跳过
        return item, photo
