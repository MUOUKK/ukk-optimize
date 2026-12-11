# -*- coding: utf-8 -*-
"""PIL 渲染层：以超采样获得抗锯齿

## 为什么需要它

tkinter 的 Canvas 绘制线条、多边形、圆弧时**不做抗锯齿**，全部是硬边像素。
这是 Tk 引擎的固有行为 —— 调整采样段数只能让圆角略平滑，无法解决整屏锯齿。

## 做法

    PIL 以 SS 倍分辨率绘制 → LANCZOS 缩放回目标尺寸 → 贴到 tkinter Canvas

`PILCanvas` 模拟 tkinter Canvas 的绘图接口（create_text / create_line /
create_polygon / create_rectangle / create_oval / create_arc），
因此既有绘制代码无需修改即可获得抗锯齿效果。

## 限制

PIL 是"烧录式"渲染，无法像 Canvas 那样按 tag 删除单个图元。
因此需要局部更新的组件（按钮悬停、指标卡刷新）改为
「各自渲染独立小图，再贴到画布对应位置」，详见 components.py。
"""
import os
import threading

from PIL import Image, ImageDraw, ImageFont, ImageTk

SS = 3                                  # 超采样倍数（3x 在观感与耗时间较平衡）
PERF = False                            # 性能模式：SS=2x、组件小图 BILINEAR（按实测耗时自动降档）
PERF_MANUAL = False                     # 用户显式选择后自动判定让位
FONT_DIR = r"C:\Windows\Fonts"

# 整页渲染互斥锁：后台渲染线程与启动期主线程预渲染串行化。
# Pillow 字体渲染内部自带全局 FT 锁，其余共享状态（_font_cache 等）按
# 「一次只有一路整页渲染」的前提使用本锁保护。
RENDER_LOCK = threading.Lock()


def set_perf(on, manual=False):
    """切换性能渲染模式（通用自适应，非特定环境判据）：

    由 shell 按**实测渲染耗时**判定是否降档 —— 真机上保持 3x 高画质，
    虚拟机/低配/无 3D 加速机器自动降到 2x + BILINEAR，像素工作量约降
    一半以上。自动路径只降不升，避免反复切换造成观感抖动。

    manual=True：用户从设置页显式选择，此后自动判定不再干预
    （PERF_MANUAL 记录用户意图，再关掉即恢复自动）。
    """
    global SS, PERF, PERF_MANUAL
    with RENDER_LOCK:
        if manual:
            PERF_MANUAL = bool(on)
        elif PERF_MANUAL:
            return
        if bool(on) == PERF:
            return
        PERF = bool(on)
        SS = 2 if PERF else 3
        _font_cache.clear()             # 缓存字号按 SS 放大加载，切档必须重建

# 字体族 -> (常规字重文件, 粗体字重文件)
_FONT_FILES = {
    "Microsoft YaHei UI": (["msyh.ttc", "msyh.ttf", "simhei.ttf"],
                           ["msyhbd.ttc", "msyhbd.ttf", "simhei.ttf"]),
    "Microsoft YaHei": (["msyh.ttc", "msyh.ttf", "simhei.ttf"],
                        ["msyhbd.ttc", "msyhbd.ttf", "simhei.ttf"]),
    "Consolas": (["consola.ttf", "cour.ttf"],
                 ["consolab.ttf", "courbd.ttf"]),
    "Courier New": (["cour.ttf"], ["courbd.ttf"]),
}
_DEFAULT_FAMILY = "Microsoft YaHei UI"
_font_cache = {}


def load_font(family, size_px, bold=False):
    """按**设计像素**尺寸加载字体（内部乘 SS）"""
    key = (family, int(size_px), bool(bold))
    hit = _font_cache.get(key)
    if hit is not None:
        return hit
    reg, bld = _FONT_FILES.get(family, _FONT_FILES[_DEFAULT_FAMILY])
    candidates = bld if bold else reg
    font = None
    for name in candidates:
        path = os.path.join(FONT_DIR, name)
        if not os.path.exists(path):
            continue
        try:
            font = ImageFont.truetype(path, max(8, int(round(size_px * SS))))
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    _font_cache[key] = font
    return font


def measure_text(text, family, size_px, bold=False):
    """PIL 字体文本宽度测量（任意线程可用，返回物理像素宽）。

    后台渲染线程调 Tk 的 tkfont.Font.measure 会抛
    「main thread is not in main loop」，故测量统一走 PIL。
    复用 load_font 缓存（内部按 SS 放大加载），宽度 = 超采样字形
    宽 ÷ SS，与 create_text 的渲染结果严格一致。中文字形回退规则
    与 PILCanvas._font 保持一致。
    """
    text = str(text)
    if not text:
        return 0
    if family not in _CJK_FAMILIES and has_cjk(text):
        family = _DEFAULT_FAMILY
    font = load_font(family, abs(size_px), bold)
    return int(round(font.getlength(text) / SS))


def _spline(points, steps=6):
    """Catmull-Rom 样条插值 —— 生成经过所有控制点的平滑曲线

    对应 tkinter `create_line(smooth=True)` 的效果（PIL 本身无此能力）。
    """
    n = len(points)
    if n < 3:
        return points
    ext = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for j in range(steps):
            t = j / steps
            t2, t3 = t * t, t * t * t
            x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(points[-1])
    return out


# tkinter anchor -> PIL anchor
_ANCHOR = {"center": "mm", "n": "ma", "s": "ms", "e": "rm", "w": "lm",
           "ne": "ra", "nw": "la", "se": "rd", "sw": "ld"}

# 含中文字形的字体族
_CJK_FAMILIES = ("Microsoft YaHei UI", "Microsoft YaHei")
# 中文字符区间（含全角标点）
_CJK_RANGES = ((0x3000, 0x303F), (0x4E00, 0x9FFF), (0xFF00, 0xFFEF))


def has_cjk(text):
    for ch in str(text):
        o = ord(ch)
        if any(lo <= o <= hi for lo, hi in _CJK_RANGES):
            return True
    return False


def _flat(coords):
    """把 (x1,y1,x2,y2,...) 或单个序列统一成坐标列表"""
    if len(coords) == 1 and isinstance(coords[0], (list, tuple)):
        return list(coords[0])
    return list(coords)


def _pair(coords):
    """相邻两值组成点，并按 SS 放大"""
    return [(coords[i] * SS, coords[i + 1] * SS)
            for i in range(0, len(coords) - 1, 2)]


def _px(v):
    return max(1, int(round(float(v) * SS)))


class PILCanvas:
    """模拟 tkinter Canvas 的绘图接口，内部用 PIL 超采样渲染。

    既有绘制代码 `cv.create_text(...)` 等无需改动。
    """

    def __init__(self, width, height, bg="#000000"):
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.bg = bg
        self.img = None
        self.d = None
        self.reset()

    # ---------------------------------------------------- 生命周期
    def reset(self):
        if self.bg is None:
            # 透明底画布：组件（按钮等）贴图时药丸四角透出下层背景，
            # 避免残留矩形底子
            self.img = Image.new("RGBA", (self.w * SS, self.h * SS),
                                 (0, 0, 0, 0))
        else:
            self.img = Image.new("RGB", (self.w * SS, self.h * SS), self.bg)
        self.d = ImageDraw.Draw(self.img)

    def resize(self, width, height):
        w, h = max(1, int(width)), max(1, int(height))
        if w != self.w or h != self.h:
            self.w, self.h = w, h
            self.reset()
            return True
        return False

    def to_pil(self, crop_h=None, quality=None):
        """缩放回目标尺寸，返回 PIL Image（后台线程可用，不触碰 Tk）

        crop_h: 只取前若干行（页面实际高度常小于预制画布高度）——
        **先裁剪再缩放**，避免对画布下方无用区域做重采样。

        quality:
          "hi"    LANCZOS —— 文字/细线锐利（整页主图固定使用）
          "fast"  BILINEAR —— 快 ~2 倍
          None    自动：性能模式下用 fast（组件小图高频刷新走此档）
        """
        img = self.img
        if crop_h and 0 < crop_h < self.h:
            img = img.crop((0, 0, img.size[0], int(crop_h) * SS))
            tw, th = self.w, int(crop_h)
        else:
            tw, th = self.w, self.h
        eff = quality if quality is not None else ("fast" if PERF else "hi")
        resample = Image.LANCZOS if eff == "hi" else Image.BILINEAR
        return img.resize((tw, th), resample)

    def to_photo(self, crop_h=None, quality=None):
        """缩放回目标尺寸并转为可贴到 Canvas 的 PhotoImage。

        创建 PhotoImage 必须发生在 Tk 主线程；后台渲染请改用 to_pil。
        """
        return ImageTk.PhotoImage(self.to_pil(crop_h, quality))

    # ---------------------------------------------------- 绘图接口
    def _font(self, font, text=""):
        if not font:
            return load_font(_DEFAULT_FAMILY, 12)
        family = font[0]
        bold = len(font) > 2 and font[2] == "bold"
        # 等宽字体（Consolas 等）不含中文字形，直接渲染会出现豆腐块。
        # 文本含中文时回退到中文字体。
        if family not in _CJK_FAMILIES and has_cjk(text):
            family = _DEFAULT_FAMILY
        return load_font(family, abs(font[1]), bold)

    def create_text(self, x, y, text="", fill=None, font=None,
                    anchor="center", **kw):
        s = str(text)
        self.d.text((float(x) * SS, float(y) * SS), s,
                    font=self._font(font, s), fill=fill or "#FFFFFF",
                    anchor=_ANCHOR.get(anchor, "mm"))

    def create_line(self, *coords, fill=None, width=1, smooth=False, **kw):
        pts = _pair(_flat(coords))
        if smooth and len(pts) >= 3:
            pts = _spline(pts)
        if len(pts) >= 2:
            self.d.line(pts, fill=fill or "#FFFFFF", width=_px(width),
                        joint="curve")

    def create_polygon(self, *coords, fill=None, outline=None, width=1,
                       smooth=False, **kw):
        pts = _pair(_flat(coords))
        if smooth and len(pts) >= 3:
            pts = _spline(pts)
        if fill:
            self.d.polygon(pts, fill=fill)
        if outline:
            self.d.line(pts + [pts[0]], fill=outline, width=_px(width),
                        joint="curve")

    def create_rectangle(self, x1, y1, x2, y2, fill=None, outline=None,
                         width=1, **kw):
        self.d.rectangle([x1 * SS, y1 * SS, x2 * SS, y2 * SS],
                         fill=fill or None, outline=outline or None,
                         width=_px(width))

    def create_oval(self, x1, y1, x2, y2, fill=None, outline=None,
                    width=1, **kw):
        self.d.ellipse([x1 * SS, y1 * SS, x2 * SS, y2 * SS],
                       fill=fill or None, outline=outline or None,
                       width=_px(width))

    def create_arc(self, x1, y1, x2, y2, start=0.0, extent=90.0,
                   style="pieslice", outline=None, width=1, **kw):
        # tkinter 的角度自 3 点钟方向**逆时针**计算，PIL 为**顺时针**，故取负
        self.d.arc([x1 * SS, y1 * SS, x2 * SS, y2 * SS],
                   start=-(start + extent), end=-start,
                   fill=outline or "#FFFFFF", width=_px(width))

    # ------------------------------------------------------ 贴图
    def create_image(self, x, y, image=None, anchor="center", **kw):
        """把 PIL 图像贴到画布（image 为设计像素尺寸，内部乘 SS 抗锯齿）。

        支持透明通道贴图；anchor 与 tkinter 一致（center/nw/ne/sw/se/n/s/e/w）。
        """
        if image is None:
            return
        try:
            im = image.convert("RGBA")
        except Exception:
            return
        iw, ih = im.size
        big = im.resize((max(1, iw * SS), max(1, ih * SS)), Image.LANCZOS)
        px, py = float(x) * SS, float(y) * SS
        a = _ANCHOR.get(anchor, "mm")
        hx = {"l": 0.0, "m": big.size[0] / 2.0,
              "r": float(big.size[0])}.get(a[0], big.size[0] / 2.0)
        hy = {"a": 0.0, "m": big.size[1] / 2.0,
              "d": float(big.size[1])}.get(a[1], big.size[1] / 2.0)
        bx = int(round(px - hx))
        by = int(round(py - hy))
        self.img.paste(big.convert("RGB"), (bx, by), big.getchannel("A"))

    # ---------------------------------------------------- 兼容
    def delete(self, *tags):
        """PIL 为烧录式渲染，无法按 tag 删除图元。

        需要局部重绘的组件改为「各自渲染独立小图再贴图」实现
        （见 components.py），本方法仅为接口兼容而保留。
        """

    def configure(self, **kw):
        if "width" in kw:
            self.w = max(1, int(kw["width"]))
        if "height" in kw:
            self.h = max(1, int(kw["height"]))
