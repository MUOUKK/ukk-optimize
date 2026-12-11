# -*- coding: utf-8 -*-
"""数据恢复：封装微软官方命令行工具 Windows File Recovery (winfr)。

winfr 为 Microsoft Store 免费应用，NTFS 模式下读取主文件表（MFT），
恢复出的文件保留原始文件名与目录结构；深度/签名模式可按文件类型
捞回久删、格式化后或损坏盘上的数据。本模块只做纯数据层封装：
检测是否安装、枚举盘符、构造命令、阻塞执行并回调进度、定位恢复目录。

约束：本模块不 import tkinter，不创建任何窗口。
"""
import os
import re
import shutil
import subprocess
import time

# 文件类型 -> 用于 /n 过滤的通配符列表（恢复全部时不传 /n）
FILE_TYPES = {
    "图片": ["*.jpg", "*.jpeg", "*.png", "*.gif", "*.bmp", "*.tif", "*.tiff",
             "*.heic", "*.raw", "*.cr2", "*.nef", "*.webp"],
    "文档": ["*.doc", "*.docx", "*.xls", "*.xlsx", "*.ppt", "*.pptx",
             "*.pdf", "*.txt", "*.rtf", "*.csv", "*.md"],
    "视频": ["*.mp4", "*.mov", "*.avi", "*.mkv", "*.wmv", "*.flv",
             "*.m4v", "*.webm", "*.ts"],
    "音频": ["*.mp3", "*.wav", "*.flac", "*.aac", "*.m4a", "*.wma", "*.ogg"],
    "压缩": ["*.zip", "*.rar", "*.7z", "*.tar", "*.gz", "*.iso"],
    "程序": ["*.exe", "*.dll", "*.msi", "*.apk", "*.deb", "*.rpm"],
}

# 恢复模式 -> winfr 开关
MODE_SWITCH = {"quick": "/regular", "deep": "/extensive"}

_CREATE_NO_WINDOW = (subprocess.CREATE_NO_WINDOW
                     if hasattr(subprocess, "CREATE_NO_WINDOW") else 0)


def is_admin() -> bool:
    """当前进程是否以管理员权限运行（winfr 访问物理卷需要管理员）。"""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def winfr_available():
    """检测 winfr 是否可用。返回 (是否可用, 可执行路径或'' )"""
    p = shutil.which("winfr")
    if p:
        return True, p
    app = os.environ.get("LOCALAPPDATA", "")
    cand = os.path.join(app, "Microsoft", "WindowsApps", "winfr.exe")
    if os.path.isfile(cand):
        return True, cand
    return False, ""


def _winget_path():
    return shutil.which("winget")


def install_winfr(on_progress=None):
    """用 winget 静默安装 Windows File Recovery。on_progress(tail_line) 后台回调。

    返回 (成功?, 信息)。需要管理员权限（winget 继承当前进程权限）。
    """
    if winfr_available()[0]:
        return True, "已安装"
    wg = _winget_path()
    if not wg:
        return False, "未检测到 winget，无法自动安装"
    cmd = [wg, "install", "--id", "Microsoft.WindowsFileRecovery",
           "--silent", "--accept-package-agreements",
           "--accept-source-agreements"]
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", creationflags=_CREATE_NO_WINDOW)
    except OSError as e:
        return False, f"启动 winget 失败：{e}"

    tail = ""
    try:
        for line in proc.stdout:
            tail = line.strip()
            if on_progress:
                on_progress(tail)
    except Exception:
        pass
    rc = proc.wait()
    if rc == 0 or winfr_available()[0]:
        return True, "安装完成"
    return False, f"安装失败（退出码 {rc}）：{tail}"


def list_drives():
    """枚举本地固定/可移动磁盘，返回 [{'letter':'C:', 'label','total','free','pct'}]"""
    from core import sysinfo
    out = []
    try:
        disks = sysinfo.get_disk_usage_list()
    except Exception:
        disks = []
    for d in disks:
        letter = str(d.get("letter", "")).rstrip("\\")
        if not letter.endswith(":"):
            letter += ":"
        out.append({
            "letter": letter,
            "label": d.get("label", "") or "",
            "total": d.get("total", "") or "",
            "free": d.get("free", "") or "",
            "pct": int(d.get("pct", 0) or 0),
        })
    return out


def _recovery_dirs(letter):
    """盘符根目录下已有的 Recovery_* 目录集合（用于定位恢复输出目录）。"""
    base = letter
    if not base.endswith("\\"):
        base += "\\"
    found = []
    try:
        for name in os.listdir(base):
            if name.startswith("Recovery_"):
                found.append(os.path.join(base, name))
    except OSError:
        pass
    return found


def _newest_recovery(letter, before):
    """在目标盘 Recovery_* 目录里挑最新一个；优先选本次新增的。"""
    after = _recovery_dirs(letter)
    candidates = [d for d in after if d not in before] or after
    if not candidates:
        return ""
    try:
        return max(candidates, key=lambda p: os.path.getmtime(p))
    except OSError:
        return candidates[0] if candidates else ""


def build_command(source, dest, mode="quick", file_types=None):
    """构造 winfr 命令列表（不含可执行路径）。file_types 为扩展名通配符列表。"""
    args = [source, dest, MODE_SWITCH.get(mode, "/regular")]
    if file_types:
        for ext in file_types:
            args += ["/n", ext]
    return args


def _run_winfr(exe, source, dest, mode="quick", file_types=None, on_progress=None):
    """用 winfr 执行恢复（阻塞）。on_progress(percent_or_None, tail_line) 后台回调。"""
    if not is_admin():
        return False, "", "数据恢复需要管理员权限，请以管理员身份运行"
    src = source.rstrip("\\")
    dst = dest.rstrip("\\")
    if src and dst and src.lower() == dst.lower():
        return False, "", "源盘与目标盘不能是同一个盘"

    before = set(_recovery_dirs(dst))
    cmd = [exe] + build_command(src, dst, mode, file_types)

    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", creationflags=_CREATE_NO_WINDOW)
    except OSError as e:
        return False, "", f"无法启动 winfr：{e}"

    # winfr 启动后可能提示继续确认，预先应答 Y
    try:
        proc.stdin.write("Y\nY\nY\n")
        proc.stdin.flush()
    except Exception:
        pass

    last_line = ""
    percent = None
    try:
        for line in proc.stdout:
            last_line = line.strip()
            m = re.search(r"(\d{1,3})\s*%", last_line)
            if m:
                percent = int(m.group(1)) / 100.0
            if on_progress:
                on_progress(percent, last_line)
    except Exception:
        pass
    rc = proc.wait()

    recdir = _newest_recovery(dst, before)
    if rc == 0:
        msg = f"恢复完成，结果目录：{recdir}" if recdir else "恢复完成"
        return True, recdir, msg
    tail = last_line or "进程异常退出"
    return False, recdir, f"恢复失败（退出码 {rc}）：{tail}"


def run_recover(source, dest, mode="quick", file_types=None, on_progress=None):
    """执行恢复（阻塞）。优先 winfr（保留文件名/目录结构），未安装时回退内置 PhotoRec。

    on_progress(percent_or_None, tail_line) 在后台线程回调。
    返回 (成功?, 恢复目录或'', 信息)。恢复目录 = 目标盘新建的 Recovery_* 文件夹。
    """
    if winfr_available()[0]:
        return _run_winfr(winfr_available()[1], source, dest, mode, file_types,
                          on_progress)
    if photorec_available()[0]:
        return run_photorec(source, dest, mode, file_types, on_progress)
    return False, "", "未检测到恢复引擎：既无 Windows File Recovery，也无内置 PhotoRec"


# ---------------- 内置 PhotoRec 兜底引擎（GPL v2+，随程序分发） ----------------
# PhotoRec 以独立子进程方式被调用（subprocess + 命令行参数通信），与 UKK 本体
# 属 GPL「单纯聚合」，UKK 自身代码无需 GPL；但对 PhotoRec 组件本身，分发时须
# 随附 GPL 许可证文本（vendor/photorec/COPYING）与其版权声明，并提供对应源码
# （vendor/photorec/source，官方 testdisk-7.2.tar.bz2）。

_PROJ_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def photorec_dir():
    """内置 PhotoRec 引擎目录（vendor/photorec，随程序分发）。"""
    return os.path.join(_PROJ_ROOT, "vendor", "photorec")


def photorec_exe():
    """内置 photorec_win.exe 完整路径；不存在返回 ''。"""
    exe = os.path.join(photorec_dir(), "photorec_win.exe")
    return exe if os.path.isfile(exe) else ""


def photorec_available():
    """内置 PhotoRec 是否可用。返回 (是否可用, exe路径或'')。"""
    exe = photorec_exe()
    if not exe:
        return False, ""
    # photorec_win.exe 依赖同目录下的 cygwin1.dll 等动态库
    if not os.path.isfile(os.path.join(os.path.dirname(exe), "cygwin1.dll")):
        return False, ""
    return True, exe


def list_physical_disks():
    """枚举物理磁盘，返回 [{'index','model','size','bytes'}]（size 为可读字符串）。"""
    from core import utils
    ok, out = utils.run_ps(
        'Get-Disk | Sort-Object Number | ForEach-Object { '
        '"$($_.Number)|$($_.FriendlyName)|$($_.Size)" }', timeout=20)
    disks = []
    if ok and out:
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|", 2)
            if len(parts) < 2 or not parts[0].strip().isdigit():
                continue
            idx = int(parts[0].strip())
            model = parts[1].strip() if len(parts) > 1 else ""
            size = parts[2].strip() if len(parts) > 2 else ""
            bytes_ = None
            if size.isdigit():
                bytes_ = int(size)
            disks.append({
                "index": idx,
                "model": model,
                "size": utils.fmt_size(bytes_) if bytes_ is not None else "",
                "bytes": bytes_,
            })
    return disks


def _letter_to_disk_index(letter):
    """盘符 -> 所在物理盘序号（Get-Disk Number）。找不到返回 None。"""
    from core import utils
    vol = letter.rstrip(":\\").upper()
    ok, out = utils.run_ps(
        f"Get-Partition -DriveLetter {vol} -ErrorAction SilentlyContinue | "
        "Get-Disk | Select-Object -First 1 -ExpandProperty Number", timeout=20)
    if ok and out.strip():
        try:
            return int(out.strip().splitlines()[0].strip())
        except ValueError:
            return None
    return None


def _photorec_device_for_index(index):
    """物理盘序号 -> PhotoRec Windows 设备名：0 -> \\\\.\\PhysicalDrive0。"""
    return "\\\\.\\PhysicalDrive" + str(index)


def build_photorec_command(dest_dir, device, mode="quick"):
    """构造 photorec 命令参数（不含可执行路径）。返回 argv 列表。

    file_types 过滤对本引擎不生效：signature 恢复始终扫描全部类型以最大化找回。
    mode: quick / deep（deep 追加 keep_corrupted_file，保留受损文件以尽量多找回）。
    """
    cmd = "partition_none,wholespace,fileopt,everything,enable"
    if mode == "deep":
        cmd += ",options,keep_corrupted_file"
    return ["/logname", os.path.join(dest_dir, "photorec.log"),
            "/d", dest_dir, "/cmd", device, cmd + ",search"]


def run_photorec(source, dest, mode="quick", file_types=None, on_progress=None):
    """用内置 PhotoRec 引擎恢复（阻塞）。source/dest 为盘符，如 "C:"。

    on_progress(percent_or_None, tail_line) 后台线程回调。
    返回 (成功?, 恢复目录或'', 信息)。
    """
    ok, exe = photorec_available()
    if not ok:
        return False, "", "内置恢复引擎缺失（vendor/photorec/photorec_win.exe）"
    if not is_admin():
        return False, "", "数据恢复需要管理员权限，请以管理员身份运行"

    disk_index = _letter_to_disk_index(source)
    if disk_index is None:
        return False, "", f"无法定位源盘 {source} 对应的物理磁盘"
    device = _photorec_device_for_index(disk_index)

    base = dest.rstrip("\\") + "\\"
    out_dir = os.path.join(base, "Recovery_" + time.strftime("%Y%m%d_%H%M%S"))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        return False, "", f"无法创建输出目录：{e}"

    before = set(_recovery_dirs(dest))
    cmd = [exe] + build_photorec_command(out_dir, device, mode)
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", creationflags=_CREATE_NO_WINDOW,
            cwd=photorec_dir())
    except OSError as e:
        return False, "", f"无法启动内置恢复引擎：{e}"

    last_line = ""
    files_found = 0
    try:
        for line in proc.stdout:
            last_line = line.strip()
            m = re.search(r"(\d+)\s*files?\s*found", last_line, re.I)
            if m:
                files_found = int(m.group(1))
            if on_progress:
                on_progress(None, last_line)
    except Exception:
        pass
    rc = proc.wait()

    recdir = _newest_recovery(dest, before)
    if rc == 0:
        msg = (f"内置引擎恢复完成，找到约 {files_found} 个文件，结果目录：{recdir}"
               if recdir else f"内置引擎恢复完成，找到约 {files_found} 个文件")
        return True, recdir, msg
    tail = last_line or "进程异常退出"
    return False, recdir, f"内置引擎恢复失败（退出码 {rc}）：{tail}"