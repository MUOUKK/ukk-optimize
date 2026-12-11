# -*- coding: utf-8 -*-
"""应用外壳：无边框窗口（自绘标题栏）+ 侧栏 + 主区

## 结构（与设计稿一致）

    root
    ├── titlebar  34px   全宽：红黄绿指示点 + 应用名 + 窗口控制（— □ ✕）
    └── body
        ├── side   208px 侧栏：品牌 + 分组导航 + 底部状态
        └── main
            ├── topbar 58px  页面标题 + 副标题 + 操作按钮
            └── content      可滚动内容区（不显示滚动条，用滚轮）

## 无边框窗口
`overrideredirect(True)` 去系统标题栏，标题栏由程序自绘。副作用与处理：
  - 不出现在任务栏 → 补 WS_EX_APPWINDOW
  - WM_NAME 丢失 → 用 SetWindowTextW 重设
  - 系统拖动、最小化失效 → 自绘标题栏拖动 / ShowWindow(SW_MINIMIZE)
  - 无缩放热区 → 监听边缘自行实现
"""
import ctypes
import sys
import threading
import time
import tkinter as tk

from . import components as C
from . import render as R
from . import theme as T
from .draw import (Surface, VirtualSurface, icon, round_rect,
                   app_icon_image, app_icon_photo, pil_to_photo)

S = T.S
_s = T._s

NAV = [
    ("总览", [
        ("dash", "gauge", "系统实时数据", None),
        ("one", "bolt", "一键优化", None),
    ]),
    ("系统优化", [
        ("clean", "trash", "垃圾清理", None),
        ("perf", "tune", "性能优化", None),
        ("startup", "power", "启动项管理", None),
        ("service", "gear", "服务管理", None),
        ("net", "globe", "网络优化", None),
        ("priv", "shield", "隐私保护", None),
        ("nv", "chip", "NVIDIA 优化", None),
    ]),
    ("工具", [
        ("backup", "db", "备份与恢复", None),
        ("kbd", "kbd", "键盘测试", None),
        ("sys", "monitor", "系统信息", None),
        ("bigfiles", "folder", "大文件管理", None),
        ("processes", "activity", "进程管理", None),
        ("shred", "shred", "文件粉碎", None),
        ("recover", "refresh", "数据恢复", None),
        ("ctxmenu", "menu", "右键菜单", None),
        ("appx", "appx", "应用卸载", None),
    ]),
]

META = {
    "dash": ("系统实时数据", "实时监控 CPU / GPU / 内存 / 磁盘 / 网络 / 电池（每 0.5 秒自动刷新）"),
    "one": ("一键优化", "一次执行多项常用优化，适合新装系统或长期未维护的机器"),
    "clean": ("垃圾清理", "清理临时文件、缓存、回收站与系统日志"),
    "perf": ("性能优化", "启动项、服务、视觉效果、电源计划、内存、游戏模式等 25 项"),
    "startup": ("启动项管理", "管理开机自启动项，每项独立开关（禁用前自动备份）"),
    "service": ("服务管理", "管理系统服务启动类型，禁用前自动备份，可随时恢复"),
    "net": ("网络优化", "TCP/IP 参数、DNS、网卡、QoS、IPv6、网络重置与诊断"),
    "priv": ("隐私保护", "遥测、广告追踪、Cortana、活动历史、位置、应用权限等 27 项"),
    "nv": ("NVIDIA 优化", "显卡检测监控、电源管理、服务控制、驱动管理与注册表深度优化"),
    "backup": ("备份与恢复", "查看所有备份记录，支持按项或按分类一键还原系统设置"),
    "kbd": ("键盘测试", "检测按键是否正常，可区分主回车与小键盘回车"),
    "sys": ("系统信息", "硬件、运行状态、磁盘、网络、电池、显示器全方位信息"),
    "bigfiles": ("大文件管理", "扫描磁盘找出占用空间最大的文件，支持逐项删除释放空间"),
    "processes": ("进程管理", "查看系统进程与资源占用，支持强制结束进程"),
    "shred": ("文件粉碎", "多轮覆写后删除文件，使其难以恢复"),
    "recover": ("数据恢复", "恢复回收站已清空或误删的文件，默认保留文件名与目录结构"),
    "ctxmenu": ("右键菜单", "列出并禁用/启用资源管理器右键菜单项"),
    "appx": ("应用卸载", "列出并卸载已安装的 UWP / 商店应用"),
    "settings": ("设置", "开机自启、关于信息与检查更新"),
}

WIN_W, WIN_H = 1200, 760


def _virtual_screen_rect():
    """虚拟屏幕矩形（所有显示器联合区域），用于把窗口安全藏在屏幕外"""
    try:
        u = ctypes.windll.user32
        x = u.GetSystemMetrics(76)      # SM_XVIRTUALSCREEN
        y = u.GetSystemMetrics(77)      # SM_YVIRTUALSCREEN
        w = u.GetSystemMetrics(78)      # SM_CXVIRTUALSCREEN
        h = u.GetSystemMetrics(79)      # SM_CYVIRTUALSCREEN
        if w and h:
            return x, y, w, h
    except Exception:
        pass
    return 0, 0, 10000, 10000


class App:
    def __init__(self, pages, log_lines=None):
        self.root = tk.Tk()
        T.init_scale(self.root)

        self.root.overrideredirect(True)
        self.root.configure(bg=T.BASE)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = _s(WIN_W), _s(WIN_H)
        self._home_x = max(0, (sw - w) // 2)   # 进入主界面后的默认位置
        self._home_y = max(0, (sh - h) // 3)
        # 启动画面期间：窗口保持映射状态（布局/渲染尺寸始终正常），但停在
        # 屏幕外 —— 加载完成后由 build_app 调 show() 移回。放虚拟屏外，
        # 避免多显示器布局下在副屏露馅。
        vx, vy, vw, vh = _virtual_screen_rect()
        self.root.geometry(f"{w}x{h}+{vx + vw + 80}+{vy + 40}")
        self.root.update_idletasks()
        self._enable_taskbar()

        # 任务栏 / 窗口图标（AI 生成，取透明底后设置）
        self._icon_photo = app_icon_photo(_s(64))
        if self._icon_photo is not None:
            try:
                self.root.iconphoto(True, self._icon_photo)
            except Exception:
                pass

        self.pages = pages
        self.current = None
        self.nav_items = {}
        self.log_lines = log_lines if log_lines is not None else []
        self.os_info = None
        self.hover_win_btn = None
        self.is_maximized = False
        self.alive = True
        self._drag = None
        self._resize = None
        self._resizing = False
        # 页面切换提速：视图缓存（photo+regions）/ 滚动位置 / 高度估算
        self._view_cache = {}
        self._scroll_pos = {}
        self._page_h = {}
        self._pending_dialog = None    # 后台线程置入，主线程消费后弹层
        # 预渲染进度（启动画面实时进度用）：总页数 / 已完成数 / 完成标志
        self._prewarm_total = 1
        self._prewarmed_n = 0
        self._prewarm_done = True      # 未开始预渲染即视为已完成

        # 整页渲染后台化（P1-3）：单渲染线程 + 最新请求槽 + seq 防乱序。
        #   _render_lock    槽/标志互斥锁（渲染线程与主线程共用）
        #   _render_req     最新请求槽 (seq, kind, pid, w, base_h)，
        #                   新请求直接顶掉旧请求（显示 > 预渲染）
        #   _render_busy    渲染线程是否在跑（锁内读写）
        #   _render_result  已发布结果 (seq, payload)，先发布再清 busy
        self._render_lock = threading.Lock()
        self._render_req = None
        self._render_seq = 0
        self._render_busy = False
        self._render_result = None
        self._render_applied = 0       # 上次已应用结果的 seq（防重复消费）
        self._render_poll_on = False   # 主线程轮询链是否在跑

        self._build()
        self._bind_resize()
        self.root.report_callback_exception = self._report_exception

        self.content_surf.app = self
        self.side_surf.app = self
        self.top_surf.app = self
        self.bar_surf.app = self
        self.navigate("dash")

    # ------------------------------------------------------------ 窗口
    def _hwnd(self):
        try:
            return int(self.root.wm_frame(), 16)
        except Exception:
            return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def _taskbar_add_tab(self, hwnd):
        """通过 ITaskbarList::AddTab 强制把窗口加进任务栏。

        overrideredirect 窗口即使设置了 WS_EX_APPWINDOW，Windows 也只在
        窗口首次显示时评估；最小化/最大化切换会让 Tk 重建包装窗口并
        重置样式 —— 表现为"程序开着但任务栏里没有图标"。AddTab 是
        官方补充入口，随时可调、立即可见。
        """
        import ctypes
        from ctypes import POINTER, WINFUNCTYPE, c_void_p

        class _GUID(ctypes.Structure):
            _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort),
                        ("d3", ctypes.c_ushort),
                        ("d4", ctypes.c_ubyte * 8)]

        def _guid(text):
            g = _GUID()
            ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text),
                                                ctypes.byref(g))
            return g

        try:
            ctypes.windll.ole32.CoInitialize(None)
            clsid = _guid("{56FDF344-FD6D-11d0-958A-006097C9A090}")  # TaskbarList
            iid = _guid("{56FDF342-FD6D-11d0-958A-006097C9A090}")    # ITaskbarList
            obj = c_void_p()
            # CLSCTX_INPROC_SERVER = 1
            ctypes.windll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                                 ctypes.byref(iid),
                                                 ctypes.byref(obj))
            if not obj:
                return
            # vtable: 0 QueryInterface 1 AddRef 2 Release 3 HrInit
            #         4 AddTab 5 DeleteTab 6 ActivateTab 7 SetActiveAlt
            vtbl = ctypes.cast(ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents,
                               POINTER(c_void_p * 8)).contents
            HrInit = WINFUNCTYPE(ctypes.c_long, c_void_p)(vtbl[3])
            AddTab = WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p)(vtbl[4])
            HrInit(obj)
            AddTab(obj, hwnd)
            self._taskbar_obj = obj        # 保住 COM 对象引用
        except Exception:
            pass

    def _ensure_taskbar(self):
        """完整恢复任务栏图标：样式 + 最小化能力 + AddTab。

        在窗口映射、最小化还原、最大化切换后调用。
        WS_MINIMIZEBOX 是无边框窗口"点任务栏图标能还原"的必要条件
        （缺了它最小化后就再也回不来，看起来像程序消失）。
        """
        try:
            u = ctypes.windll.user32
            hwnd = self._hwnd()
            GWL_STYLE, GWL_EXSTYLE = -16, -20
            WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00020000, 0x00010000
            WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = 0x00040000, 0x00000080
            style = u.GetWindowLongW(hwnd, GWL_STYLE)
            u.SetWindowLongW(hwnd, GWL_STYLE,
                             style | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
            ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE,
                             (ex & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW)
            u.SetWindowTextW(hwnd, "UKK 优化")
            self._taskbar_add_tab(hwnd)
        except Exception:
            pass

    def _enable_taskbar(self):
        """兼容旧名：等价于 _ensure_taskbar"""
        self._ensure_taskbar()

    def show(self):
        """进入主界面：把窗口从屏幕外移回默认位置并置前（启动画面结束后调用）"""
        try:
            self.root.geometry(f"+{self._home_x}+{self._home_y}")
            self.root.update_idletasks()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.attributes("-topmost", False)
        except Exception:
            pass

    def request_redraw(self, delay_ms=90):
        """页面请求重绘：90ms 内合并（连续操作只重绘一次），快速反馈。

        页面代码请用本方法代替 `app.need_redraw = True` ——
        后者要等 main.refresh 的 1 秒轮询才被消费，点击后明显迟滞。

        线程规则：**主线程**调用走 after 快速消费；**后台线程**调用
        （如采集线程完成）只能置标志，由 main.refresh 每秒消费 ——
        Tk 的 after/控件操作在非主线程不可靠，会静默丢失。
        """
        if not self.alive:
            return
        self._redraw_pending = True
        import threading
        if threading.current_thread() is not threading.main_thread():
            self.need_redraw = True             # 后台线程：交主线程轮询
            return
        if not getattr(self, "_redraw_scheduled", False):
            self._redraw_scheduled = True

            def consume():
                self._redraw_scheduled = False
                if self._redraw_pending and self.alive:
                    self._redraw_pending = False
                    self.redraw_page()

            try:
                self.root.after(delay_ms, consume)
            except Exception:
                pass

    def _report_exception(self, exc, val, tb):
        if not self.alive:
            return
        import traceback
        traceback.print_exception(exc, val, tb)

    def minimize(self):
        try:
            ctypes.windll.user32.ShowWindow(self._hwnd(), 6)      # SW_MINIMIZE
        except Exception:
            try:
                self.root.iconify()
            except Exception:
                pass

    def toggle_max(self):
        try:
            self.is_maximized = not self.is_maximized
            ctypes.windll.user32.ShowWindow(self._hwnd(),
                                            3 if self.is_maximized else 9)
            self.draw_titlebar()
            self._ensure_taskbar()     # 状态切换后 Tk 可能重置包装窗口样式
        except Exception:
            pass

    def close(self):
        """关闭窗口：先解绑全局事件，避免销毁后 Tk 调用已失效的绑定"""
        self.alive = False
        try:
            hub = getattr(self, "hub", None)
            if hub:
                hub.stop()               # 让后台采集线程退出，避免退出时崩溃
        except Exception:
            pass
        # 渲染线程收尾：清空请求槽并等当前渲染退出（最多 2 秒），
        # 避免窗口销毁后线程仍在绘制/触碰字体缓存
        try:
            with self._render_lock:
                self._render_req = None
            t0 = time.monotonic()
            while time.monotonic() - t0 < 2:
                with self._render_lock:
                    if not self._render_busy:
                        break
                time.sleep(0.05)
        except Exception:
            pass
        try:
            from ui.pages import keyboard as _kb
            _kb.unbind_keys()               # 卸载底层键盘钩子
        except Exception:
            pass
        for seq in ("<Motion>", "<Button-1>", "<B1-Motion>", "<ButtonRelease-1>"):
            try:
                self.root.unbind_all(seq)
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    # -------------------------------------------------- 边缘调整大小
    _EDGE_CURSOR = {"n": "size_ns", "s": "size_ns", "w": "size_we", "e": "size_we",
                    "nw": "size_nw_se", "se": "size_nw_se",
                    "ne": "size_ne_sw", "sw": "size_ne_sw"}

    def _edge_hit(self, x, y):
        w, h = self.root.winfo_width(), self.root.winfo_height()
        e = _s(6)
        hor = "w" if x < e else ("e" if x > w - e else "")
        ver = "n" if y < e else ("s" if y > h - e else "")
        return (ver + hor) or None

    def _bind_resize(self):
        self.root.bind_all("<Motion>", self._edge_motion, add="+")
        self.root.bind_all("<Button-1>", self._edge_press, add="+")
        self.root.bind_all("<B1-Motion>", self._edge_drag, add="+")
        self.root.bind_all("<ButtonRelease-1>", self._edge_release, add="+")

    def _edge_motion(self, e):
        if self._resize:
            return
        d = self._edge_hit(e.x, e.y)
        try:
            self.root.configure(cursor=self._EDGE_CURSOR.get(d, ""))
        except Exception:
            pass

    def _edge_press(self, e):
        d = self._edge_hit(e.x, e.y)
        if not d:
            return
        self._resize = (d, e.x_root, e.y_root, self.root.winfo_x(),
                        self.root.winfo_y(), self.root.winfo_width(),
                        self.root.winfo_height())
        self._resizing = True

    def _edge_drag(self, e):
        if not self._resize:
            return
        d, sx, sy, ox, oy, ow, oh = self._resize
        dx, dy = e.x_root - sx, e.y_root - sy
        x, y, w, h = ox, oy, ow, oh
        mw, mh = _s(960), _s(620)
        if "e" in d:
            w = max(mw, ow + dx)
        if "s" in d:
            h = max(mh, oh + dy)
        if "w" in d:
            w = max(mw, ow - dx)
            x = ox + (ow - w)
        if "n" in d:
            h = max(mh, oh - dy)
            y = oy + (oh - h)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _edge_release(self, _):
        if self._resize:
            self._resize = None
            self._resizing = False
            self._invalidate_view_cache()   # 窗口尺寸变了，页面缓存失效
            self.redraw_page()

    # ------------------------------------------------------------ 构建
    def _build(self):
        # ---- 标题栏（全宽，兼作拖动区）
        self.bar = tk.Canvas(self.root, height=T.TITLEBAR_H, bg=T.BASE,
                             highlightthickness=0)
        self.bar.pack(fill="x", side="top")
        self.bar_surf = Surface(self.bar, T.BASE)
        self.bar_surf.attach()
        self.bar.bind("<Configure>", lambda e: self.draw_titlebar(), add="+")
        self.bar.bind("<Button-1>", self._drag_start, add="+")
        self.bar.bind("<B1-Motion>", self._drag_move, add="+")
        self.bar.bind("<ButtonRelease-1>", self._drag_end, add="+")
        self.bar.bind("<Double-Button-1>", lambda e: self.toggle_max(), add="+")

        # ---- 下方：侧栏 + 主区
        body = tk.Frame(self.root, bg=T.MAIN)
        body.pack(fill="both", expand=True)

        self.side = tk.Canvas(body, width=T.SIDEBAR_W, bg=T.BASE,
                              highlightthickness=0)
        self.side.pack(side="left", fill="y")
        self.side_surf = Surface(self.side, T.BASE)
        self.side_surf.attach()
        self.side.bind("<Configure>", lambda e: self.draw_sidebar(), add="+")

        main = tk.Frame(body, bg=T.MAIN)
        main.pack(side="left", fill="both", expand=True)

        self.top = tk.Canvas(main, height=T.TOPBAR_H, bg=T.MAIN,
                             highlightthickness=0)
        self.top.pack(fill="x")
        self.top_surf = Surface(self.top, T.MAIN)
        self.top_surf.attach()
        self.top.bind("<Configure>", lambda e: self.draw_topbar(), add="+")

        # 常驻执行日志面板（对齐旧版 PanedWindow 底栏：所有页面共享、
        # 不随页面滚动、始终可见）
        # 注意：必须先 pack logbar（side=bottom）再 pack wrap（expand），
        # 否则 wrap 先吃掉全部空间，logbar 被挤到窗口外不可见
        self.logbar = tk.Canvas(main, height=T._s(216), bg=T.MAIN,
                                highlightthickness=0)
        self.logbar.pack(fill="x", side="bottom")
        self.logbar_surf = Surface(self.logbar, T.MAIN)
        self.logbar_surf.attach()
        self._log_count_drawn = -1
        self._log_view_off = 0          # 从最新往回的偏移行数（0=跟随最新）
        self.logbar.bind("<Configure>", lambda e: self.draw_logbar(), add="+")
        self.logbar.bind("<MouseWheel>", self._on_log_wheel, add="+")

        # 无边框窗口的键盘焦点修复：点击窗口任意处 / 切换页面时补设
        self.root.bind("<Button-1>",
                       lambda e: self._ensure_key_focus(), add="+")
        self.root.after(600, self._ensure_key_focus)
        self.root.bind("<Map>",
                       lambda e: self._ensure_taskbar(), add="+")

        self.wrap = tk.Canvas(main, bg=T.MAIN, highlightthickness=0)
        self.wrap.pack(fill="both", expand=True)
        self.content = tk.Canvas(self.wrap, bg=T.MAIN, highlightthickness=0)
        self.win = self.wrap.create_window(0, 0, window=self.content, anchor="nw")
        self.content_surf = Surface(self.content, T.MAIN)
        self.content_surf.attach()


        self.wrap.bind("<Configure>", self._on_wrap_resize, add="+")
        self.content.bind("<Configure>",
                          lambda e: self.wrap.configure(scrollregion=self.wrap.bbox("all")),
                          add="+")
        for widget in (self.wrap, self.content):
            widget.bind("<MouseWheel>", self._on_wheel, add="+")

    def _on_wrap_resize(self, e):
        if not self.alive:
            return
        self.wrap.itemconfigure(self.win, width=e.width)
        if self._resizing:
            return
        # 宽度变化 → 缓存视图全部失效（高度变化只需重排当前页）
        self._invalidate_view_cache()
        self.redraw_page()

    def _on_wheel(self, e):
        self.wrap.yview_scroll(int(-e.delta / 120), "units")

    def _drag_start(self, e):
        if not self.alive:
            return
        self._drag = (e.x_root - self.root.winfo_x(),
                      e.y_root - self.root.winfo_y())

    def _drag_move(self, e):
        if self._drag and self.alive:
            self.root.geometry(f"+{e.x_root - self._drag[0]}"
                               f"+{e.y_root - self._drag[1]}")

    def _drag_end(self, _):
        self._drag = None

    # ------------------------------------------------------------ 标题栏
    def draw_titlebar(self):
        if not self.alive:
            return
        surf = self.bar_surf
        w = self.bar.winfo_width()
        if w <= 1:
            w = max(1, self.root.winfo_width())
        h = T.TITLEBAR_H
        self.bar.delete("widget")
        surf.clear()
        surf.begin(w, h)
        cv = surf.cv
        F = T.fonts()

        cv.create_rectangle(0, 0, w, h, fill=T.BASE)
        cv.create_line(0, h - 1, w, h - 1, fill=T.LINE)

        # 左侧指示点（取自设计稿的窗口装饰）
        for i, col in enumerate((T.DANGER, T.WARN, T.OK)):
            cx = S(13) + i * S(15)
            cv.create_oval(cx - S(4.5), h / 2 - S(4.5), cx + S(4.5), h / 2 + S(4.5),
                           fill=col)

        # 右侧窗口控制（最小化 / 最大化-还原 / 关闭）
        bw, bh = S(34), h
        close_x = w - S(8) - bw
        max_x = close_x - bw
        min_x = max_x - bw
        controls = (
            ("min", "win_min", self.minimize),
            ("max", "win_restore" if self.is_maximized else "win_max", self.toggle_max),
            ("close", "win_close", self.close),
        )
        for i, (key, ic_name, act) in enumerate(controls):
            bx = min_x + i * bw
            hov = self.hover_win_btn == key
            if hov:
                round_rect(cv, bx, 0, bx + bw, h, 0,
                           fill=("#3A2026" if key == "close" else T.HOVER))
            col = T.DANGER if (hov and key == "close") else T.TEXT3
            icon(cv, ic_name, bx + (bw - S(14)) / 2, (h - S(14)) / 2, S(14), col)
            surf.add(bx, 0, bx + bw, h, on_click=lambda a, f=act: f(),
                     on_hover=lambda r, on, p=False, k=key:
                     (None if p else self._win_hover(k, on)), data=key)

        surf.blit()

    def _win_hover(self, name, on):
        if not self.alive:
            return
        val = name if on else None
        if val != self.hover_win_btn:
            self.hover_win_btn = val
            self.draw_titlebar()

    # ------------------------------------------------------------ 侧栏
    def draw_logbar(self):
        """常驻执行日志面板：标题行（含条数/清空按钮）+ 日志区"""
        if not self.alive:
            return
        surf = self.logbar_surf
        w = self.logbar.winfo_width()
        if w <= 1:
            w = max(1, self.root.winfo_width() - _s(T.SIDEBAR_W) - _s(4))
        h = T._s(216)
        surf.begin(w, h)
        surf.clear()
        cv = surf.cv
        F = T.fonts()
        x = T.PAD_PAGE
        cw = w - T.PAD_PAGE * 2

        n = len(self.log_lines)
        # 可见行数（与 log_panel 内部算法一致）
        panel_h = h - _s(46)
        visible = max(1, int((panel_h - _s(20)) // _s(23)))
        # 滚动偏移：0=跟随最新；上翻查看历史，新日志不强行拉回
        self._log_view_off = max(0, min(self._log_view_off, n - visible))
        end = n - self._log_view_off
        shown = self.log_lines[max(0, end - visible):end]
        right = f"共 {n} 条" + (f" · 查看 {end - len(shown)}–{end} 条"
                                if self._log_view_off else "")
        C.section_title(surf, x, _s(6), "执行日志", right=right,
                        right_x=x + cw)
        C.log_panel(surf, x, _s(38), cw, panel_h, shown)
        self._log_count_drawn = n
        surf.blit()

    def _on_log_wheel(self, e):
        """日志面板滚轮：上翻查历史、下翻回到最新"""
        if not self.alive:
            return
        step = 1 if e.delta > 0 else -1
        self._log_view_off += step
        if self._log_view_off < 0:
            self._log_view_off = 0
        self.draw_logbar()

    def draw_sidebar(self):
        if not self.alive:
            return
        surf = self.side_surf
        sw = T.SIDEBAR_W
        # 侧栏高度 = 窗口高 − 标题栏高（不能用窗口设计高度兜底）
        h = self.side.winfo_height()
        if h <= 1:
            h = _s(WIN_H) - T.TITLEBAR_H
        surf.begin(sw, h)
        surf.clear()
        cv = surf.cv
        F = T.fonts()

        cv.create_rectangle(0, 0, sw, h, fill=T.BASE)
        cv.create_line(sw - 1, 0, sw - 1, h, fill=T.LINE)

        # 品牌（.brand：padding 6px 14px 14px，mark 26×26 r7，n 14px，v 10px）
        _mark = app_icon_image(_s(26))
        if _mark is not None:
            cv.create_image(S(27), S(19), image=_mark, anchor="center")
        cv.create_text(S(49), S(19), text="UKK 优化", fill=T.TEXT,
                       font=F.brand, anchor="w")

        y = S(46)
        for group, items in NAV:
            # 分组标题：药丸胶囊（TAG_BG 底 + 亮色粗体文字）
            y += S(6)
            tw = F.measure(group, F.navgroup)
            pad, ph = S(10), S(18)
            round_rect(cv, S(14), y, S(14) + tw + pad * 2, y + ph,
                       S(9), fill=T.TAG_BG)
            cv.create_text(S(14) + pad + tw / 2, y + ph / 2, text=group,
                           fill=T.TEXT, font=F.navgroup, anchor="center")
            y += ph + S(5)
            for pid, ic, title, _badge in items:
                self.nav_items[pid] = (ic, title)
                on = pid == self.current
                col = T.ACCENT if on else T.TEXT2
                # .nav: padding 7px 14px，margin 0 8px，高 = 7+14+7 ≈ 28
                item_h = S(28)
                if on:
                    round_rect(cv, S(8), y, sw - S(8), y + item_h, T.R_BTN,
                               fill=T.ACCENT_BG)
                    round_rect(cv, S(8), y + S(6), S(10), y + item_h - S(6),
                               S(1), fill=T.ACCENT)
                icon(cv, ic, S(18), y + (item_h - S(14)) / 2, S(14), col)
                cv.create_text(S(41), y + item_h / 2, text=title, fill=col,
                               font=F.nav_on if on else F.nav, anchor="w")
                # 数字徽章已按用户要求移除
                surf.add(S(8), y, sw - S(8), y + item_h,
                         on_click=lambda r, p=pid: self.navigate(p), data=pid)
                y += item_h

        # 底部状态（.side .foot：padding 10px 14px 2px，line-height 1.7）
        # 末行中心 = fy + S(50)，距窗口底边须留足一个行高（≈15px），
        # 否则下半截会被边缘裁掉 —— 对应效果图的 padding-bottom:2px + 渲染余量
        fy = h - S(70)
        cv.create_line(S(14), fy - S(2), sw - S(14), fy - S(2), fill=T.LINE)
        admin = bool(getattr(self, "is_admin", False))
        cv.create_text(S(14), fy + S(14),
                       text="● 管理员权限已启用" if admin else "○ 未以管理员身份运行",
                       fill=T.OK if admin else T.WARN, font=F.foot, anchor="w")
        info = self.os_info or {}
        cap = (info.get("caption") or "").replace("Microsoft ", "")
        bld = info.get("build") or ""
        arc = info.get("arch") or ""
        cv.create_text(S(14), fy + S(32), text=cap or "正在读取系统信息…",
                       fill=T.TEXT3, font=F.foot, anchor="w")
        cv.create_text(S(14), fy + S(50),
                       text=(f"Build {bld} · {arc}" if bld and arc else ""),
                       fill=T.TEXT3, font=F.foot, anchor="w")

        # 底部设置入口（胶囊按钮）：齿轮图标 + 「设置」二字，与 Build 版本行同一行
        gear_on = self.current == "settings"
        gear_hover = getattr(self, "_gear_hover", False)
        col = T.ACCENT if (gear_hover or gear_on) else T.TEXT3
        pill_h = S(20)
        pill_w = S(56)
        gx = sw - S(14) - pill_w
        gcy = fy + S(50)
        gy = gcy - pill_h / 2
        if gear_hover or gear_on:
            round_rect(cv, gx, gy, gx + pill_w, gy + pill_h, pill_h / 2,
                       fill=(T.HOVER if gear_hover else T.ACCENT_BG))
        else:
            round_rect(cv, gx, gy, gx + pill_w, gy + pill_h, pill_h / 2,
                       outline=T.LINE)
        gsize = S(12)
        icon(cv, "gear", gx + S(10), gcy - gsize / 2, gsize, col)
        cv.create_text(gx + S(10) + gsize + S(5), gcy, text="设置",
                       fill=col, font=F.caption, anchor="w")
        surf.add(gx - S(4), gy - S(4), gx + pill_w + S(4), gy + pill_h + S(4),
                 on_click=lambda r: self.navigate("settings"),
                 on_hover=lambda r, on, p=False:
                     (None if p else self._gear_hover_set(on)),
                 data="settings")

        surf.blit()

    def _gear_hover_set(self, on):
        """齿轮悬停状态：仅在悬停变化时重绘侧栏，避免高频重绘"""
        if not self.alive:
            return
        val = bool(on)
        if val != getattr(self, "_gear_hover", False):
            self._gear_hover = val
            self.draw_sidebar()

    # ------------------------------------------------------------ 页顶栏
    def draw_topbar(self):
        if not self.alive:
            return
        surf = self.top_surf
        w = self.top.winfo_width()
        if w <= 1:
            w = max(1, self.root.winfo_width() - T.SIDEBAR_W)
        h = T.TOPBAR_H
        self.top.delete("widget")
        surf.clear()
        surf.begin(w, h)
        cv = surf.cv
        F = T.fonts()

        cv.create_rectangle(0, 0, w, h, fill=T.MAIN)
        cv.create_line(0, h - 1, w, h - 1, fill=T.LINE)

        # .topbar: padding 0 20px，h1 15.5px，sub 11px（margin-top 3px）
        title, sub = META.get(self.current, ("", ""))
        cv.create_text(T.PAD_PAGE, S(22), text=title, fill=T.TEXT,
                       font=F.h1, anchor="w")
        cv.create_text(T.PAD_PAGE, S(41), text=sub, fill=T.TEXT3,
                       font=F.sub, anchor="w")

        # 右侧操作按钮（.btn.sm：高 25px，padding 0 10px，11.5px）
        bh = S(29)
        cy = (h - bh) / 2
        bx = w - T.PAD_PAGE
        pending = []
        for label in ("清空日志", "导出报告"):
            bwid = C.btn_width(label, small=True)
            bx -= bwid
            pending.append((bx, bwid, label))
            bx -= S(9)

        surf.blit()

        for px, bwid, label in pending:
            C.Btn(surf, px, cy, bwid, bh, label, kind="secondary",
                  small=True, on_click=lambda l=label: self.on_top_action(l))

    def on_top_action(self, label):
        if label == "清空日志":
            self.log_lines.clear()
            self.draw_logbar()
        elif label == "导出报告":
            self._export_report()

    def _export_report(self):
        """把执行日志导出为文本文件（ alongside 程序 logs 目录）"""
        import time as _t
        import os as _os
        out_dir = _os.path.join(_os.path.dirname(_os.path.dirname(
            _os.path.abspath(__file__))), "logs")
        try:
            _os.makedirs(out_dir, exist_ok=True)
            path = _os.path.join(out_dir, f"报告-{_t.strftime('%Y%m%d-%H%M%S')}.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"UKK 优化 · 执行日志导出  {_t.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 60 + "\n")
                for it in self.log_lines:
                    t, lv = it[0], it[1]
                    src = it[2] if len(it) >= 5 else ""
                    msg = it[3] if len(it) >= 5 else it[2]
                    f.write(f"{t} [{lv:5s}] {(f'[{src}] ' if src else '')}{msg}\n")
            self.log(f"报告已导出：{path}", "OK", src="系统")
            self.draw_logbar()
        except Exception as e:
            self.log(f"报告导出失败: {e}", "ERROR", src="系统")
            self.draw_logbar()

    # ------------------------------------------------------------ 页面
    def navigate(self, pid):
        if pid not in self.pages:
            return
        prev = self.current
        self._scroll_pos[prev] = self.wrap.yview()[0:1]
        self.current = pid
        self._ensure_key_focus()    # 切页后补设键盘焦点（无边框窗口两路径共用）
        # 键盘测试页解除输入法（中文 IME 会把字母键拦成 VK_PROCESSKEY），
        # 离开时恢复
        try:
            from ui.pages import keyboard as _kb
            _kb.set_ime_off(self.root, pid == "kbd")
        except Exception:
            pass
        # 先重绘标题栏与侧栏并立即刷新 —— 高亮先动起来，消除"点了没反应"
        self.draw_topbar()
        self.draw_sidebar()
        try:
            self.side.update_idletasks()
            self.top.update_idletasks()
        except Exception:
            pass

        cv = self.content
        if prev and prev != pid:
            try:
                cv.itemconfigure(f"pg_{prev}", state="hidden")
            except Exception:
                pass

        w = self.wrap.winfo_width()
        cached = self._view_cache.get(pid)
        if cached and cached.get("w") == w and w > 1:
            # 命中缓存：直接贴图（<10ms），不重渲染
            self.content_surf.import_view(cached["view"])
            vh = cached["view"].get("h") or 1
            cv.configure(width=w, height=max(int(vh), self.wrap.winfo_height()))
            self.wrap.configure(scrollregion=(0, 0, w, int(vh)))
            y = self._scroll_pos.get(pid, 0.0)
            try:
                self.wrap.yview_moveto(y)
            except Exception:
                pass
            self._page_on_show(pid)
            return

        self.wrap.yview_moveto(0)
        self.redraw_page()
        y = self._scroll_pos.get(pid, 0.0)
        if y:
            try:
                self.wrap.yview_moveto(y)
            except Exception:
                pass
        self._page_on_show(pid)

    def redraw_page(self):
        """触发当前页重绘。

        P1-3 起为异步：PIL 整页绘制移入后台渲染线程（240ms 级的
        LANCZOS 缩放不再冻结界面），主线程轮询到结果后仅做 PhotoImage
        创建与贴图回放（10ms 级）。请求经槽合并，连续操作只渲染最新。
        """
        if not self.alive:
            return
        if not self.current:
            return
        self._request_render("show", self.current)

    # ------------------------------------------- 整页渲染后台化（P1-3）
    def _request_render(self, kind, pid):
        """登记渲染请求；渲染线程空闲则启动，并起主线程轮询链。

        主线程调用：读取布局宽度与页高估算。显示请求可随时顶掉
        预渲染请求（槽替换）；旧结果靠 seq 与 pid/宽度校验丢弃。
        """
        if not self.alive or pid not in self.pages:
            return
        w = self.wrap.winfo_width()
        if w <= 1:                       # 窗口未映射期间拿不到布局宽度
            w = self.root.winfo_width()
        if w <= 1:                       # 兜底：设计初始窗宽，保证照常渲染
            w = _s(WIN_W)
        base_h = self._page_h.get(pid) or max(self.wrap.winfo_height(),
                                              _s(600))
        with self._render_lock:
            self._render_seq += 1
            self._render_req = (self._render_seq, kind, pid, w, base_h)
            if self._render_busy:
                return                   # 槽已更新，运行中的线程下一轮会取到
            self._render_busy = True
        threading.Thread(target=self._render_loop, daemon=True).start()
        if not self._render_poll_on:
            self._render_poll_on = True
            try:
                self.root.after(40, self._render_poll)
            except Exception:
                self._render_poll_on = False

    def _render_loop(self):
        """渲染线程主体：取槽 → 离屏渲染 → 发布结果，循环至无请求。

        只做纯数据工作（PIL 绘制、组件贴图录制），绝不触碰 Tk。
        """
        while True:
            with self._render_lock:
                item = self._render_req
                self._render_req = None
                if item is None:
                    self._render_busy = False
                    return
            seq, kind, pid, w, base_h = item
            if not self.alive:
                with self._render_lock:
                    self._render_busy = False
                return
            payload = None
            try:
                payload = self._render_offscreen(kind, pid, w, base_h)
            except Exception as e:
                self.log(f"后台渲染异常({pid}): {e}", "WARN", src="系统")
                payload = None
            # 先发布结果、再清 busy：轮询端锁内成对读 (busy, result)，
            # 不会停在「结果已发布但标志已清」的空窗
            with self._render_lock:
                if payload is not None:
                    self._render_result = (seq, payload)

    def _render_offscreen(self, kind, pid, w, base_h):
        """在渲染线程内用虚拟表面完成整页绘制，返回回放所需数据。

        3 轮高度估算（每轮计时），随后锁外按最慢一轮判定自适应降档
        （set_perf 内部也要拿 RENDER_LOCK，锁内调用会自死锁）。
        """
        draw = self.pages[pid]
        wtag = f"pg_{pid}"
        surf = VirtualSurface(self, T.MAIN)
        est = max(base_h, _s(600))
        h = est
        round_times = []
        if kind == "prewarm":
            # 预渲染不触发页面的自动任务（如垃圾清理自动扫描）
            self._preloading = True
        try:
            with R.RENDER_LOCK:          # 整页渲染全局串行（字体缓存等共享）
                for _ in range(3):
                    t0 = time.perf_counter()
                    surf.clear()
                    surf.begin(w, est, widget_tag=wtag)
                    h = draw(surf, 0, 0, w, 0)
                    round_times.append(time.perf_counter() - t0)
                    if h <= est:
                        break
                    est = int(h) + _s(24)
            pil = surf.pc.to_pil(int(h), quality="hi") if surf.pc else None
            data = {
                "kind": kind, "pid": pid, "w": w, "h": int(h), "wtag": wtag,
                "pil": pil,
                "ops": list(surf.canvas.ops),
                "regions": list(surf.regions),
                "widgets": list(surf.widgets),
                "metrics": getattr(surf, "metrics", None),
            }
            surf.pc = None               # 尽快释放超采样大图
            surf.cv = None
        finally:
            if kind == "prewarm":
                self._preloading = False
        # 自适应降档（通用判据：实测渲染耗时，非特定环境）——
        # 在 RENDER_LOCK 之外调用，避免与 set_perf 内部加锁互等死锁
        if max(round_times) > 0.26:
            R.set_perf(True)
        if data["pil"] is None:
            return None
        return data

    def _render_poll(self):
        """主线程轮询：消费已发布结果，必要时续链。

        判停条件为锁内第二次成对读 (busy, result)，配合渲染线程
        「先发布结果再清 busy」的顺序，无竞态空窗。
        """
        if not self.alive:
            self._render_poll_on = False
            return
        result = None
        with self._render_lock:
            result = self._render_result
        if result is not None:
            seq, payload = result
            with self._render_lock:
                if self._render_result is result:
                    self._render_result = None     # 认领，防重复消费
            if seq != self._render_applied:
                self._render_applied = seq
                try:
                    if payload["kind"] == "prewarm":
                        self._apply_prewarm(payload)
                    else:
                        self._apply_render(payload)
                except Exception as e:
                    self.log(f"页面应用异常: {e}", "WARN", src="系统")
        with self._render_lock:
            busy = self._render_busy
            res = self._render_result
        if busy or res is not None:
            try:
                self.root.after(40, self._render_poll)
            except Exception:
                self._render_poll_on = False
        else:
            self._render_poll_on = False

    def _replay_ops(self, cv, ops, wtag):
        """在真实画布回放组件贴图（主线程）：PhotoImage + create_image。

        owner 组件回写 item/photo 并把绘制表面切到真实 content_surf，
        悬停/点击/更新链路继续可用；owner 为 None 的图按 P1-5 登记
        _kept_photos[item]（新图覆盖回收，不再无限累积）。
        """
        for op in ops:
            owner, x, y, pil, tag = op
            photo = pil_to_photo(pil)
            try:
                item = cv.create_image(x, y, image=photo, anchor="nw",
                                       tags=tag)
            except Exception:
                continue
            if owner is None:
                kept = getattr(cv, "_kept_photos", None)
                if kept is None:
                    kept = cv._kept_photos = {}
                kept[item] = photo
            else:
                owner.item = item
                owner.photo = photo
                owner.s = self.content_surf

    def _apply_render(self, data):
        """应用显示渲染结果：校验后贴主图、回放组件、入视图缓存。

        过期（期间已切页 / 窗口宽度已变）则整体丢弃，等待新请求。
        """
        pid = data["pid"]
        w = data["w"]
        if pid != self.current or w != self.wrap.winfo_width():
            return
        cv = self.content
        wtag = data["wtag"]
        h = data["h"]
        photo = pil_to_photo(data["pil"])
        cv.delete("page")
        cv.delete(wtag)
        cv.create_image(0, 0, image=photo, anchor="nw", tags="page")
        cv.tag_lower("page")
        self._replay_ops(cv, data["ops"], wtag)

        surf = self.content_surf
        surf._photo = photo
        surf.regions = data["regions"]
        surf.widget_tag = wtag
        if data["metrics"] is not None:
            surf.metrics = data["metrics"]

        self._page_h[pid] = h
        self._view_cache[pid] = {
            "view": {"photo": photo, "regions": data["regions"],
                     "widget_tag": wtag, "w": w, "h": h},
            "w": w,
            "widgets": data["widgets"],     # 组件保活链（photo 由组件自持）
        }
        cv.configure(width=w, height=max(h, self.wrap.winfo_height()))
        self.wrap.configure(scrollregion=(0, 0, w, h))

    def _apply_prewarm(self, data):
        """应用预渲染结果：不入画布主图，组件组隐藏，仅进视图缓存。"""
        pid = data["pid"]
        w = data["w"]
        if pid == self.current or pid in self._view_cache:
            return                      # 已被真实渲染/已缓存：作废
        if w != self.wrap.winfo_width():
            return                      # 窗口宽度已变，作废
        cv = self.content
        wtag = data["wtag"]
        photo = pil_to_photo(data["pil"])
        self._replay_ops(cv, data["ops"], wtag)
        try:
            cv.itemconfigure(wtag, state="hidden")
        except Exception:
            pass
        self._page_h[pid] = data["h"]
        self._view_cache[pid] = {
            "view": {"photo": photo, "regions": data["regions"],
                     "widget_tag": wtag, "w": w, "h": data["h"]},
            "w": w,
            "widgets": data["widgets"],
        }

    # ---------------------------------------------- 启动预加载
    def start_prewarm(self, delay=900):
        """启动后逐页后台预渲染：全部就绪后任何页面切换都是秒开。

        渲染在渲染线程执行；主线程 tick 只在渲染空闲时发送下一页
        请求，显示请求随时顶掉预渲染槽，界面交互零冻结。
        """
        self._preloading = False
        self._prewarm_total = max(1, len(self.pages) - 1)
        self._prewarmed_n = 0
        self._prewarm_done = False
        self.root.after(delay, self._prewarm_tick)

    def _prewarm_tick(self):
        """预渲染调度（主线程）：空闲时发下一页请求，全部就绪后收工。

        空闲 = 无渲染线程在跑且无待消费结果 —— 预渲染绝不顶掉
        显示请求；某页渲染失败（结果作废）会留在 pending 下次重发。
        """
        if not self.alive:
            return
        pending = [p for p in self.pages
                   if p not in self._view_cache and p != self.current]
        self._prewarmed_n = self._prewarm_total - len(pending)
        if not pending:
            self._preloading = False
            self._prewarm_done = True
            return
        with self._render_lock:
            idle = not self._render_busy and self._render_result is None
        if idle:
            self._request_render("prewarm", pending[0])
        self.root.after(250, self._prewarm_tick)

    def _page_on_show(self, pid):
        """进入页面后的可选钩子：页面模块定义 on_show(app) 则调用。

        用于缓存命中路径 —— 预渲染/缓存画面可能早于后台数据
        （如 NVIDIA 监控的 nvidia-smi 采集），页面借此刷新。
        """
        draw = self.pages.get(pid)
        mod = sys.modules.get(draw.__module__) if draw else None
        if mod and hasattr(mod, "on_show"):
            try:
                mod.on_show(self)
            except Exception as e:
                self.log(f"{pid} on_show 异常: {e}", "WARN")

    def _invalidate_view_cache(self):
        """窗口尺寸等外部条件变化时，缓存的页面视图全部失效"""
        self._view_cache.clear()
        self._page_h.clear()
        cv = self.content
        for pid in self.pages:
            try:
                cv.delete(f"pg_{pid}")
            except Exception:
                pass

    # ---------------------------------------------------- 键盘焦点修复
    def _ensure_key_focus(self):
        """无边框窗口（overrideredirect）在 Windows 上被激活后，
        键盘焦点常常并未落到 Tk 的消息窗口（不经过 WM_SETFOCUS
        标准路径）——表现为鼠标事件正常、键盘事件全部丢失
        （键盘测试页由此失效，旧版带系统标题栏无此问题）。

        在点击窗口 / 切换页面时用 Win32 SetFocus 显式补设到
        Tk 的内部窗口（winfo_id）。
        """
        try:
            u = ctypes.windll.user32
            hwnd = int(self.root.winfo_id())
            top = u.GetParent(hwnd) or hwnd
            if u.GetForegroundWindow() != top:
                u.SetForegroundWindow(top)
            u.SetFocus(hwnd)
        except Exception:
            pass

    # ------------------------------------------------------------ 弹层
    def _consume_pending_dialog(self):
        p = self._pending_dialog
        if p is None:
            return
        self._pending_dialog = None
        try:
            self.dialog(p[0], p[1], p[2])
        except Exception:
            pass

    def _close_dialog(self):
        d = getattr(self, "_dialog", None)
        self._dialog = None
        if d:
            for top in d.get("tops", []):
                try:
                    top.destroy()
                except Exception:
                    pass

    def _dialog_act(self, cb):
        self._close_dialog()
        if cb:
            cb()

    @staticmethod
    def _top_hwnd(top):
        """取 Toplevel 的顶层包装窗口句柄（winfo_id 只是客户区子窗口，
        分层属性必须设在包装窗口上，否则透明/颜色键全部静默失效）"""
        try:
            s = top.wm_frame()
            if s:
                return ctypes.c_void_p(int(s, 16))
        except Exception:
            pass
        try:
            ctypes.windll.user32.GetParent.restype = ctypes.c_void_p
            ctypes.windll.user32.GetParent.argtypes = [ctypes.c_void_p]
            return ctypes.windll.user32.GetParent(
                ctypes.c_void_p(top.winfo_id()))
        except Exception:
            return ctypes.c_void_p(top.winfo_id())

    @staticmethod
    def _win_alpha(top, alpha):
        """窗口整体半透明（LWA_ALPHA）：弹窗黑色遮罩透出后面的程序界面，
        类似系统 UAC 的毛玻璃遮罩。设置失败则静默保持不透明。"""
        try:
            top.update_idletasks()
            hwnd = App._top_hwnd(top)
            u32 = ctypes.windll.user32
            GWL_EXSTYLE, WS_EX_LAYERED, LWA_ALPHA = -20, 0x00080000, 0x2
            gwl = u32.GetWindowLongPtrW
            gwl.restype = ctypes.c_ssize_t
            gwl.argtypes = [ctypes.c_void_p, ctypes.c_int]
            swl = u32.SetWindowLongPtrW
            swl.restype = ctypes.c_ssize_t
            swl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            sla = u32.SetLayeredWindowAttributes
            sla.restype = ctypes.c_int
            sla.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                            ctypes.c_ubyte, ctypes.c_uint]
            swl(hwnd, GWL_EXSTYLE, gwl(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED)
            sla(hwnd, 0, alpha, LWA_ALPHA)
        except Exception:
            pass

    @staticmethod
    def _win_colorkey(top, color):
        """颜色键透明：把指定颜色的像素变为全透明并穿透点击
        （用于弹窗卡片圆角外的边角区域）"""
        try:
            top.update_idletasks()
            hwnd = App._top_hwnd(top)
            u32 = ctypes.windll.user32
            GWL_EXSTYLE, WS_EX_LAYERED, LWA_COLORKEY = -20, 0x00080000, 0x1
            gwl = u32.GetWindowLongPtrW
            gwl.restype = ctypes.c_ssize_t
            gwl.argtypes = [ctypes.c_void_p, ctypes.c_int]
            swl = u32.SetWindowLongPtrW
            swl.restype = ctypes.c_ssize_t
            swl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            sla = u32.SetLayeredWindowAttributes
            sla.restype = ctypes.c_int
            sla.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                            ctypes.c_ubyte, ctypes.c_uint]
            swl(hwnd, GWL_EXSTYLE, gwl(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED)
            v = int(color.lstrip("#"), 16)
            cr = ((v & 0xFF) << 16) | (v & 0xFF00) | ((v >> 16) & 0xFF)
            sla(hwnd, ctypes.c_uint32(cr), 0, LWA_COLORKEY)
        except Exception:
            pass

    def dialog(self, title, lines, actions):
        """自绘模态弹层：深色遮罩 + 居中卡片，风格与主界面一致。

        title:   标题
        lines:   [(文本, 颜色), ...] 或 [文本, ...]
        actions: [(按钮文案, 样式, 回调), ...]  样式: primary/secondary/danger/ghost
        """
        self._close_dialog()
        px = self.root.winfo_rootx()
        py = self.root.winfo_rooty()
        pw = max(1, self.root.winfo_width())
        ph = max(1, self.root.winfo_height())

        # 遮罩层：整窗深色半透明，点击空白处关闭
        MASK_BG = "#04060A"
        mask = tk.Toplevel(self.root)
        mask.overrideredirect(True)
        mask.configure(bg=MASK_BG)
        mask.geometry(f"{pw}x{ph}+{px}+{py}")
        self._win_alpha(mask, 170)
        mcv = tk.Canvas(mask, bg=MASK_BG, highlightthickness=0,
                        cursor="hand2")
        mcv.pack(fill="both", expand=True)
        mcv.bind("<Button-1>", lambda e: self._close_dialog())
        mask.bind("<Escape>", lambda e: self._close_dialog(), add="+")

        # 卡片层：独立不透明小窗，圆角外像素用颜色键透明
        KEY_BG = "#010204"
        card = tk.Toplevel(self.root)
        card.overrideredirect(True)
        card.configure(bg=KEY_BG)
        cv = tk.Canvas(card, bg=KEY_BG, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        surf = Surface(cv, KEY_BG)
        surf.attach()
        card.bind("<Escape>", lambda e: self._close_dialog(), add="+")

        self._dialog = {"tops": [mask, card], "surf": surf, "cv": cv}
        cw, ch, cx0, cy0 = self._dialog_draw(title, lines, actions, pw, ph)
        card.geometry(f"{int(cw)}x{int(ch)}+{int(px + cx0)}+{int(py + cy0)}")
        self._win_colorkey(card, KEY_BG)

        # 绑定主窗口为 owner（须在窗口映射后：wrapper 已创建）：
        # 弹窗 z 序跟随主窗口同进同退，用户点击其它程序时一起退后，
        # 不再悬空盖在别的程序上。失败则退回全局置顶保底可见。
        def _as_int(p):
            """_hwnd/_top_hwnd 可能返回 c_void_p，统一解为 int（直接
            c_void_p(c_void_p) 会抛 TypeError，曾致绑定被静默吞掉）"""
            return p.value if isinstance(p, ctypes.c_void_p) else (p or 0)

        try:
            u32 = ctypes.windll.user32
            u32.SetWindowLongPtrW.restype = ctypes.c_void_p
            u32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                              ctypes.c_void_p]
            u32.GetWindowLongPtrW.restype = ctypes.c_void_p
            u32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            owner = _as_int(self._hwnd())
            ok_owner = True
            for top in (mask, card):
                h = _as_int(App._top_hwnd(top))
                # 返回值是旧 owner（无主时为 None），不能当成败标志 —— 以读回为准
                u32.SetWindowLongPtrW(ctypes.c_void_p(h), -8,
                                      ctypes.c_void_p(owner))
                if _as_int(u32.GetWindowLongPtrW(ctypes.c_void_p(h),
                                                 -8)) != owner:
                    ok_owner = False
        except Exception:
            ok_owner = False
        if not ok_owner:
            for top in (mask, card):
                try:
                    top.attributes("-topmost", True)
                except Exception:
                    pass

        mask.lift()
        card.lift()
        return card

    def _dialog_draw(self, title, lines, actions, w, h):
        d = self._dialog
        surf = d["surf"]
        F = T.fonts()

        cw = _s(480)
        pad = _s(24)
        title_h = _s(26)
        btn_h = _s(34)
        # 正文按可用宽度折行（长文本如高风险项列表直接画会横向溢出卡片）
        avail = cw - pad * 2
        body = []
        for ln in lines:
            if isinstance(ln, (tuple, list)):
                text, color = ln[0], (ln[1] if len(ln) > 1 else T.TEXT2)
            else:
                text, color = ln, T.TEXT2
            for seg in self._wrap_by_width(text, F.label, avail):
                body.append((seg, color))
        body_h = _s(22) * max(1, len(body))
        ch = pad + title_h + _s(8) + body_h + _s(22) + btn_h + pad
        ch = max(ch, _s(170))
        cx0 = (w - cw) / 2
        cy0 = (h - ch) / 2

        surf.begin(int(cw), int(ch), widget_tag="dialog")
        surf.clear()
        cv = surf.cv

        round_rect(cv, 0, 0, cw, ch, T.R_CARD,
                   fill=T.CARD, outline=T.LINE2)

        cv.create_text(pad, pad + _s(6), text=title, fill=T.TEXT,
                       font=F.h1, anchor="w")
        by = pad + title_h + _s(8)
        for text, color in body:
            cv.create_text(pad, by, text=text, fill=color,
                           font=F.label, anchor="w")
            by += _s(22)

        # 按钮（右对齐）
        spacing = _s(10)
        widths = [C.btn_width(lb) for lb, _k, _c in actions]
        total = sum(widths) + spacing * max(0, len(actions) - 1)
        x0 = cw - pad - total
        by_btn = ch - pad - btn_h
        for (label, kind, cb), bw in zip(actions, widths):
            C.Btn(surf, int(x0), int(by_btn), int(bw), int(btn_h), label,
                  kind=kind, on_click=lambda c=cb: self._dialog_act(c))
            x0 += bw + spacing

        surf.blit()
        return cw, ch, cx0, cy0

    @staticmethod
    def _wrap_by_width(text, font, max_w):
        """逐字符测宽折行，返回行列表（空文本返回 ['']）"""
        text = str(text)
        if not text:
            return [""]
        F_ = T.fonts()
        lines, cur = [], ""
        for ch in text:
            if cur and F_.measure(cur + ch, font) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        return lines or [""]

    def run(self):
        self.root.mainloop()
