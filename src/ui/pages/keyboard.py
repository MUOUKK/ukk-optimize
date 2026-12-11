# -*- coding: utf-8 -*-
"""页面：键盘测试

检测按键是否正常：整幅键盘图实时高亮按下的按键，
主回车（Return）与小键盘回车（KP_Enter）分别独立键帽。

IME 处理：中文输入法激活时字母键被拦截为 VK_PROCESSKEY(229)，
Tk 收到的不是真实按键 —— 本页进入时用 ImmAssociateContext 解除
输入法上下文，离开时恢复。
"""
import ctypes
import queue
import threading

from ui import components as C
from ui import theme as T
from ui.draw import round_rect

S = T.S
PAD = T.PAD_PAGE

_ime_saved = {}                       # 顶层 hwnd -> 原 IME 上下文句柄


def set_ime_off(root, off):
    """进入键盘测试页解除输入法（off=True），离开时恢复（off=False）

    根因：HWND/HIMC 是句柄，ctypes 未声明 argtypes/restype 时会按 32 位
    int 传参，64 位下句柄高位被截断，ImmAssociateContext 作用到错误窗口
    而无效，中文输入法照常拦截按键弹候选 —— 这里显式声明类型保证句柄完整。
    """
    u = ctypes.windll.user32
    imm = ctypes.windll.imm32
    HWND = ctypes.c_void_p
    HIMC = ctypes.c_void_p
    try:
        u.GetAncestor.argtypes = [HWND, ctypes.c_uint]
        u.GetAncestor.restype = HWND
        u.GetParent.argtypes = [HWND]
        u.GetParent.restype = HWND
        imm.ImmAssociateContext.argtypes = [HWND, HIMC]
        imm.ImmAssociateContext.restype = HIMC
        child = int(root.winfo_id())
        top_h = u.GetAncestor(child, 2)            # GA_ROOT
        if not top_h:
            top_h = u.GetParent(child)
        top = int(top_h) if top_h else child
        # 焦点实际落在 child（winfo_id），而是顶层 top；两者都解除，避免
        # 子窗口不继承顶层 IME 关联导致候选仍弹出。
        targets = [child] + ([top] if top != child else [])
        if off:
            for t in targets:
                if t not in _ime_saved:
                    _ime_saved[t] = imm.ImmAssociateContext(t, None)
        else:
            for t in targets:
                old = _ime_saved.pop(t, None)
                if old:
                    imm.ImmAssociateContext(t, old)
    except Exception:
        pass

# (标签, 行, 列, 宽, [keysym...])  行 0=F 区，1=数字区，依次往下
_ROWS = [
    [("Esc", 0, 0, 1, ["Escape"]),
     ("F1", 0, 2, 1, ["F1"]), ("F2", 0, 3, 1, ["F2"]), ("F3", 0, 4, 1, ["F3"]),
     ("F4", 0, 5, 1, ["F4"]), ("F5", 0, 6.5, 1, ["F5"]), ("F6", 0, 7.5, 1, ["F6"]),
     ("F7", 0, 8.5, 1, ["F7"]), ("F8", 0, 9.5, 1, ["F8"]),
     ("F9", 0, 11, 1, ["F9"]), ("F10", 0, 12, 1, ["F10"]), ("F11", 0, 13, 1, ["F11"]),
     ("F12", 0, 14, 1, ["F12"])],
    [("`", 1, 0, 1, ["grave"]), ("1", 1, 1, 1, ["1"]), ("2", 1, 2, 1, ["2"]),
     ("3", 1, 3, 1, ["3"]), ("4", 1, 4, 1, ["4"]), ("5", 1, 5, 1, ["5"]),
     ("6", 1, 6, 1, ["6"]), ("7", 1, 7, 1, ["7"]), ("8", 1, 8, 1, ["8"]),
     ("9", 1, 9, 1, ["9"]), ("0", 1, 10, 1, ["0"]), ("-", 1, 11, 1, ["minus"]),
     ("=", 1, 12, 1, ["equal"]), ("退格", 1, 13, 2, ["BackSpace"]),
     ("Num", 1, 15, 1, ["Num_Lock"]), ("/", 1, 16, 1, ["KP_Divide"]),
     ("*", 1, 17, 1, ["KP_Multiply"]), ("-", 1, 18, 1, ["KP_Subtract"])],
    [("Tab", 2, 0, 1.5, ["Tab"]), ("Q", 2, 1.5, 1, ["q"]), ("W", 2, 2.5, 1, ["w"]),
     ("E", 2, 3.5, 1, ["e"]), ("R", 2, 4.5, 1, ["r"]), ("T", 2, 5.5, 1, ["t"]),
     ("Y", 2, 6.5, 1, ["y"]), ("U", 2, 7.5, 1, ["u"]), ("I", 2, 8.5, 1, ["i"]),
     ("O", 2, 9.5, 1, ["o"]), ("P", 2, 10.5, 1, ["p"]), ("[", 2, 11.5, 1, ["bracketleft"]),
     ("]", 2, 12.5, 1, ["bracketright"]), ("\\", 2, 13.5, 1.5, ["backslash"]),
     ("7", 2, 15, 1, ["7", "KP_7"]), ("8", 2, 16, 1, ["8", "KP_8"]),
     ("9", 2, 17, 1, ["9", "KP_9"]), ("+", 2, 18, 1, ["KP_Add"])],
    [("大写锁定", 3, 0, 1.75, ["Caps_Lock"]), ("A", 3, 1.75, 1, ["a"]),
     ("S", 3, 2.75, 1, ["s"]), ("D", 3, 3.75, 1, ["d"]), ("F", 3, 4.75, 1, ["f"]),
     ("G", 3, 5.75, 1, ["g"]), ("H", 3, 6.75, 1, ["h"]), ("J", 3, 7.75, 1, ["j"]),
     ("K", 3, 8.75, 1, ["k"]), ("L", 3, 9.75, 1, ["l"]), (";", 3, 10.75, 1, ["semicolon"]),
     ("'", 3, 11.75, 1, ["apostrophe"]), ("回车", 3, 12.75, 2.25, ["Return"]),
     ("4", 3, 15, 1, ["4", "KP_4"]), ("5", 3, 16, 1, ["5", "KP_5"]),
     ("6", 3, 17, 1, ["6", "KP_6"])],
    [("Shift", 4, 0, 2.25, ["Shift_L"]), ("Z", 4, 2.25, 1, ["z"]), ("X", 4, 3.25, 1, ["x"]),
     ("C", 4, 4.25, 1, ["c"]), ("V", 4, 5.25, 1, ["v"]), ("B", 4, 6.25, 1, ["b"]),
     ("N", 4, 7.25, 1, ["n"]), ("M", 4, 8.25, 1, ["m"]), (",", 4, 9.25, 1, ["comma"]),
     (".", 4, 10.25, 1, ["period"]), ("/", 4, 11.25, 1, ["slash"]),
     ("Shift", 4, 12.25, 2.75, ["Shift_R"]),
     ("1", 4, 15, 1, ["1", "KP_1"]), ("2", 4, 16, 1, ["2", "KP_2"]),
     ("3", 4, 17, 1, ["3", "KP_3"]), ("回车", 4, 18, 1, ["KP_Enter"])],
    [("Ctrl", 5, 0, 1.25, ["Control_L"]), ("Win", 5, 1.25, 1.25, ["Super_L", "Win_L"]),
     ("Alt", 5, 2.5, 1.25, ["Alt_L"]), ("Space", 5, 3.75, 6.25, ["space"]),
     ("Alt", 5, 10, 1.25, ["Alt_R"]), ("Fn", 5, 11.25, 1.25, ["Fn"]),
     ("菜单", 5, 12.5, 1.25, ["Menu"]), ("Ctrl", 5, 13.75, 1.25, ["Control_R"]),
     ("↑", 5, 15.5, 1, ["Up"]), ("←", 5, 16.75, 1, ["Left"]),
     ("↓", 5, 17.75, 1, ["Down"]), ("→", 5, 18.75, 1, ["Right"])],
]

_key_pos = {}                     # keysym -> (row, col, w)
for _row in _ROWS:
    for _label, _r, _c, _w, _syms in _row:
        for _s in _syms:
            _key_pos.setdefault(_s, (_r, _c, _w))

_state = {"pressed": set(), "counts": {}, "last": "—"}
_KW = 44                          # 单键宽（设计像素）
_KH = 40
_KGAP = 5


# keysym → Win32 虚拟键（IME 拦截按下事件时，用 GetAsyncKeyState 反查物理键）
_VK_MAP = {
    "space": 0x20, "Return": 0x0D, "BackSpace": 0x08, "Tab": 0x09,
    "Escape": 0x1B, "Caps_Lock": 0x14, "Num_Lock": 0x90,
    "Shift_L": 0xA0, "Shift_R": 0xA1, "Control_L": 0xA2, "Control_R": 0xA3,
    "Alt_L": 0xA4, "Alt_R": 0xA5, "Up": 0x26, "Down": 0x28,
    "Left": 0x25, "Right": 0x27, "Menu": 0x5B,
    "minus": 0xBD, "equal": 0xBB, "grave": 0xC0,
    "bracketleft": 0xDB, "bracketright": 0xDD, "backslash": 0xDC,
    "semicolon": 0xBA, "apostrophe": 0xDE, "comma": 0xBC, "period": 0xBE,
    "slash": 0xBF,
}
for _i in range(26):
    _VK_MAP[chr(97 + _i)] = 0x41 + _i          # a-z
for _i in range(10):
    _VK_MAP[str(_i)] = 0x30 + _i               # 0-9
for _i in range(12):
    _VK_MAP[f"F{_i + 1}"] = 0x70 + _i          # F1-F12
_VK_SCAN = sorted(_VK_MAP.items(), key=lambda kv: kv[1])


def _scan_pressed():
    """IME 拦截（keycode 229）时，用 GetAsyncKeyState 找出刚按下的物理键"""
    u = ctypes.windll.user32
    fallback = None
    for sym, vk in _VK_SCAN:
        st = u.GetAsyncKeyState(vk)
        if st & 0x8001 == 0x8001:              # 按下且是本次刚按下
            return sym
        if st & 0x8000 and fallback is None:
            fallback = sym
    return fallback


# ---------------------------------------------------------- 底层键盘钩子
# 为什么不用 Tk 的 <KeyPress> 绑定：
#   1) 无边框窗口的 Win32 键盘焦点链不完整，按键事件时有时无；
#   2) 中文输入法激活时字母键被拦成 VK_PROCESSKEY(229)，keysym 失效；
#   3) 低级钩子（WH_KEYBOARD_LL）拿到的是物理键码，且扩展标志位
#      （LLKHF_EXTENDED）能精确区分主/小键盘回车、左右 Shift 等。
#
# 架构（2026-09 连按闪退实测定位后重写）：
#   低级钩子回调在【安装线程】的消息泵里同步执行。装在 Tk 主线程时，
#   回调嵌在 mainloop 的消息分发内重入 Python/Tk，连按会触发
#   "PyEval_RestoreThread" fatal error（进程无声闪退，WER/事件日志无记录）。
#   因此钩子装在专用守护线程（自带 GetMessage 泵），回调只往 SimpleQueue
#   投 (keysym, down) 纯数据；Tk 主线程 40ms after 循环消费队列更新
#   _state 再 request_redraw —— Tk 只在主线程触碰（工程铁律）。

import ctypes.wintypes as _wt


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", _wt.DWORD), ("scanCode", _wt.DWORD),
                ("flags", _wt.DWORD), ("time", _wt.DWORD),
                ("dwExtraInfo", ctypes.c_void_p)]


_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int,
                               _wt.WPARAM, ctypes.POINTER(_KBDLLHOOKSTRUCT))

_hook_handle = None
_hook_proc_ref = None            # 保住回调对象不被 GC（否则钩子静默失效）
_hook_thread_id = 0              # 钩子线程 id（退出时 PostThreadMessageW 用）
_hook_ready = threading.Event()  # 钩子线程安装完成（或失败）后置位
_evq = queue.SimpleQueue()       # 钩子线程 → 主线程的按键事件队列


def _vk_sym(vk, extended):
    """(虚拟键, 扩展标志) → 键盘图 keysym；未映射返回 None"""
    if 0x41 <= vk <= 0x5A:                       # A-Z
        return chr(97 + vk - 0x41)
    if 0x30 <= vk <= 0x39:                       # 0-9（数字排 / 小键盘共享键帽）
        return chr(48 + vk)
    if 0x70 <= vk <= 0x7B:                       # F1-F12
        return f"F{vk - 0x6F}"
    if vk == 0x0D:
        return "KP_Enter" if extended else "Return"
    if vk == 0x10:
        return "Shift_R" if extended else "Shift_L"
    if vk == 0x11:
        return "Control_R" if extended else "Control_L"
    if vk == 0x12:
        return "Alt_R" if extended else "Alt_L"
    if vk == 0x25:
        return "Left"
    if vk == 0x26:
        return "Up"
    if vk == 0x27:
        return "Right"
    if vk == 0x28:
        return "Down"
    return {
        0x08: "BackSpace", 0x09: "Tab",
        0x13: "Pause", 0x14: "Caps_Lock", 0x1B: "Escape",
        0x20: "space", 0x5B: "Win_L", 0x5C: "Win_R",
        0x90: "Num_Lock", 0x91: "Scroll", 0xA0: "Shift_L", 0xA1: "Shift_R",
        0xA2: "Control_L", 0xA3: "Control_R", 0xA4: "Alt_L", 0xA5: "Alt_R",
        0xBA: "semicolon", 0xBB: "equal", 0xBC: "comma", 0xBD: "minus",
        0xBE: "period", 0xBF: "slash", 0xC0: "grave",
        0xDB: "bracketleft", 0xDC: "backslash", 0xDD: "bracketright",
        0xDE: "apostrophe",
    }.get(vk)


def _hook_pump():
    """钩子线程：安装 WH_KEYBOARD_LL 并跑消息泵（回调在本线程执行）"""
    global _hook_handle, _hook_thread_id
    u = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    k32.GetCurrentThreadId.restype = ctypes.c_uint
    u.GetMessageW.argtypes = [ctypes.POINTER(_wt.MSG), ctypes.c_void_p,
                              ctypes.c_uint, ctypes.c_uint]
    u.GetMessageW.restype = ctypes.c_int
    u.PostThreadMessageW.argtypes = [ctypes.c_uint, ctypes.c_uint,
                                     _wt.WPARAM, _wt.LPARAM]

    _hook_thread_id = k32.GetCurrentThreadId()
    _hook_handle = u.SetWindowsHookExW(13, _hook_proc_ref, None, 0)
    _hook_ready.set()                     # 失败时 _hook_handle 为 None
    if not _hook_handle:
        return
    msg = _wt.MSG()
    while True:
        r = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if r in (0, -1):                  # 0=WM_QUIT（unbind 注入），-1=错误
            break
    try:
        u.UnhookWindowsHookEx(_hook_handle)
    except Exception:
        pass
    _hook_handle = None


_tick_on = False


def _start_tick(app):
    """Tk 主线程 40ms after 循环：消费按键事件队列 → 更新 _state → 请求重绘"""
    global _tick_on
    if _tick_on:
        return
    _tick_on = True

    def tick():
        global _tick_on
        if not getattr(app, "alive", True):
            _tick_on = False
            return
        applied = False
        while True:
            try:
                sym, down = _evq.get_nowait()
            except queue.Empty:
                break
            if getattr(app, "current", None) != "kbd":
                continue                  # 不在键盘页：丢弃（与旧钩子一致）
            applied = True
            if down:
                _state["pressed"].add(sym)
                _state["last"] = _pretty(sym)
            elif sym in _state["pressed"]:
                _state["counts"][sym] = _state["counts"].get(sym, 0) + 1
                _state["pressed"].discard(sym)
                _state["last"] = _pretty(sym)
        if applied:
            app.request_redraw(50)        # 50ms 合并窗口 ≈ 旧 60ms 节流手感
        try:
            app.root.after(40, tick)
        except Exception:
            _tick_on = False

    try:
        app.root.after(40, tick)
    except Exception:
        _tick_on = False


def bind_keys(root, app):
    """安装全局键盘钩子与消费循环（main 启动时调用一次；仅 kbd 页消费）"""
    global _hook_proc_ref

    u = ctypes.windll.user32
    WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
    WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0104, 0x0105
    # HHOOK / LRESULT 是 64 位值，未声明 argtypes/restype 会按 32 位截断
    # （工程约定：ctypes 句柄必须显式声明）
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC,
                                    ctypes.c_void_p, ctypes.c_uint]
    u.SetWindowsHookExW.restype = ctypes.c_void_p
    u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                 _wt.WPARAM, _wt.LPARAM]
    u.CallNextHookEx.restype = ctypes.c_ssize_t
    u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

    def proc(n_code, w_param, l_param):
        # 钩子线程上下文：只投队列（纯数据），绝不触碰 Tk / app 方法
        try:
            if n_code == 0:
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                if down or up:
                    info = l_param.contents
                    sym = _vk_sym(info.vkCode, bool(info.flags & 0x01))
                    if sym:
                        _evq.put((sym, down))
        except Exception:
            pass
        return u.CallNextHookEx(None, n_code, w_param,
                                ctypes.cast(l_param, ctypes.c_void_p).value or 0)

    _hook_proc_ref = _HOOKPROC(proc)
    threading.Thread(target=_hook_pump, daemon=True,
                     name="kbd-hook").start()
    _start_tick(app)


def unbind_keys():
    """卸载键盘钩子（窗口销毁时调用）：通知钩子线程退出"""
    global _hook_handle
    if _hook_thread_id:
        try:
            # WM_QUIT 让 GetMessageW 返回 0，泵线程自行卸载钩子后退出
            ctypes.windll.user32.PostThreadMessageW(_hook_thread_id, 0x0012,
                                                    0, 0)
        except Exception:
            pass
    if _hook_handle:
        # 兜底卸载（泵线程也会卸一次，重复调用只返回 FALSE，无害）
        try:
            ctypes.windll.user32.UnhookWindowsHookEx(_hook_handle)
        except Exception:
            pass
    _hook_handle = None


def _pretty(sym):
    m = {"Return": "主回车", "KP_Enter": "小键盘回车", "space": "空格",
         "BackSpace": "退格", "Caps_Lock": "大写锁定", "Shift_L": "左 Shift",
         "Shift_R": "右 Shift", "Control_L": "左 Ctrl", "Control_R": "右 Ctrl",
         "Alt_L": "左 Alt", "Alt_R": "右 Alt", "Escape": "Esc",
         "Tab": "Tab", "Num_Lock": "数字锁定", "Up": "方向 ↑", "Down": "方向 ↓",
         "Left": "方向 ←", "Right": "方向 →", "Menu": "菜单键"}
    return m.get(sym, sym.upper() if len(sym) == 1 else sym)


def draw(surf, ox, oy, w, h):
    app = surf.app
    cv = surf.cv
    F = T.fonts()
    x = PAD
    y = T.PAD_TOP
    cw = w - PAD * 2

    n_pressed = len(_state["pressed"])
    n_tested = len(_state["counts"])
    total_press = sum(_state["counts"].values())

    # ---------------- 统计条 ----------------
    stats = [(str(n_tested), "已测按键", True),
             (str(total_press), "累计按键次数", False),
             (_pretty(_state["last"]), "最后按下", False)]
    bar_h, _ = C.scanbar(surf, x, y, cw, stats)
    y += bar_h + S(18)

    # ---------------- 键盘图 ----------------
    kw, kh, gap = S(_KW), S(_KH), S(_KGAP)
    kb_w = 20 * (kw + gap)
    kb_h = 6 * (kh + gap)
    kb_x = x + (cw - kb_w) / 2

    C.section_title(surf, x, y, "键盘布局",
                    right=f"当前按下 {n_pressed} 键", right_x=x + cw)
    y += S(32)

    cv.create_text(kb_x - S(14), y - S(10),
                   text="", fill=T.TEXT3, font=F.tiny)   # 占位（无副作用）
    round_rect(cv, kb_x - S(14), y - S(10), kb_x + kb_w + S(14),
               y + kb_h + S(10), S(12), fill=T.CARD, outline=T.LINE)
    for row in _ROWS:
        for label, r, c, cw_, syms in row:
            kx = kb_x + c * (kw + gap)
            ky = y + r * (kh + gap)
            on = any(s in _state["pressed"] for s in syms)
            w_px = cw_ * kw + (cw_ - 1) * gap
            fill = T.ACCENT if on else "#1B2530"
            txt_col = "#04222B" if on else T.TEXT2
            round_rect(cv, kx, ky, kx + w_px, ky + kh, S(5),
                       fill=fill, outline=T.LINE2 if not on else T.ACCENT)
            cv.create_text(kx + w_px / 2, ky + kh / 2, text=label,
                           fill=txt_col, font=F.tiny)
    y += kb_h + S(16)

    cv.create_text(x, y + S(6),
                   text="说明：按下的按键以青色高亮；主回车（⏎）与小键盘回车为独立键帽，"
                        "可分别验证。窗口失焦时按键不会被记录。",
                   fill=T.TEXT3, font=F.note, anchor="w")
    y += S(30)

    return y
