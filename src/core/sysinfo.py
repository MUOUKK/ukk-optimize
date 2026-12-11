# -*- coding: utf-8 -*-
"""系统信息：全方位硬件、运行状态、磁盘、网络、电池、显示器"""
import ctypes
import os
import string
import threading
from core.utils import run_ps, fmt_size

kernel32 = ctypes.WinDLL("kernel32")


# ==================== 系统概览 ====================

def get_os_info() -> dict:
    """操作系统信息"""
    ok, out = run_ps(
        "$os = Get-CimInstance Win32_OperatingSystem; "
        "$cs = Get-CimInstance Win32_ComputerSystem; "
        "$os.Caption + '|' + $os.Version + '|' + $os.BuildNumber + '|' + "
        "$os.OSArchitecture + '|' + $cs.Manufacturer + '|' + $cs.Model + '|' + "
        "$cs.SystemFamily + '|' + $cs.SystemSKUNumber + '|' + "
        "($os.InstallDate).ToString('yyyy-MM-dd') + '|' + "
        "($os.LastBootUpTime).ToString('yyyy-MM-dd HH:mm:ss') + '|' + "
        "$cs.UserName + '|' + $cs.Domain + '|' + $cs.PartOfDomain", timeout=30)
    d = {}
    if ok and out:
        parts = out.split("|")
        keys = ["caption", "version", "build", "arch", "manufacturer", "model",
                "family", "sku", "install_date", "last_boot", "user", "domain", "in_domain"]
        for i, k in enumerate(keys):
            d[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
    return d


# ==================== CPU ====================

def get_cpu_info() -> dict:
    """CPU 详细信息"""
    ok, out = run_ps(
        "$c = Get-CimInstance Win32_Processor | Select-Object -First 1; "
        "$c.Name + '|' + $c.Manufacturer + '|' + $c.NumberOfCores + '|' + "
        "$c.NumberOfLogicalProcessors + '|' + $c.MaxClockSpeed + '|' + "
        "$c.CurrentClockSpeed + '|' + $c.L2CacheSize + '|' + $c.L3CacheSize + '|' + "
        "$c.SocketDesignation + '|' + $c.VirtualizationFirmwareEnabled + '|' + "
        "$c.LoadPercentage", timeout=30)
    d = {}
    if ok and out:
        parts = out.split("|")
        keys = ["name", "manufacturer", "cores", "threads", "max_freq",
                "cur_freq", "l2_cache", "l3_cache", "socket", "virt", "load"]
        for i, k in enumerate(keys):
            v = parts[i].strip() if i < len(parts) else ""
            d[k] = v if v else "—"
    return d


# ==================== 内存 ====================

def get_memory_info() -> dict:
    """内存信息（总量 + 每条详情）"""
    ok, out = run_ps(
        "$ms = Get-CimInstance Win32_PhysicalMemory; "
        "$total = ($ms | Measure-Object Capacity -Sum).Sum; "
        "$lines = @(); foreach($m in $ms) { "
        "$lines += ($m.BankLabel + ';' + $m.DeviceLocator + ';' + "  
        "$m.Capacity + ';' + $m.Speed + ';' + $m.Manufacturer + ';' + "
        "$m.PartNumber + ';' + $m.ConfiguredClockSpeed + ';' + $m.MemoryType + ';' + "
        "$m.SMBIOSMemoryType) }; "
        "$total.ToString() + '||' + ($lines -join '##')", timeout=30)
    d = {"total": 0, "slots": []}
    if ok and out:
        sections = out.split("||", 1)
        try:
            d["total"] = int(sections[0].strip())
        except (ValueError, IndexError):
            pass
        if len(sections) > 1 and sections[1].strip():
            for line in sections[1].split("##"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split(";")
                keys = ["bank", "locator", "capacity", "speed", "manufacturer",
                        "part_number", "configured_speed", "mem_type", "smbios_type"]
                stick = {}
                for i, k in enumerate(keys):
                    stick[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
                # SMBIOS 内存类型转可读
                smbios = stick.get("smbios_type", "")
                ddr_map = {"20": "DDR", "21": "DDR2", "24": "DDR3",
                           "26": "DDR4", "34": "DDR5", "27": "DDR4", "0": "—"}
                stick["ddr_type"] = ddr_map.get(smbios, f"Type {smbios}")
                d["slots"].append(stick)
    return d


# ==================== 显卡 ====================

def get_gpu_info() -> list:
    """显卡信息列表（支持多显卡）"""
    ok, out = run_ps(
        "$gpus = Get-CimInstance Win32_VideoController; "
        "$lines = @(); foreach($g in $gpus) { "
        "$lines += ($g.Name + ';' + [math]::Round($g.AdapterRAM/1MB,0) + ';' + "
        "$g.DriverVersion + ';' + $g.DriverDate + ';' + "
        "$g.CurrentHorizontalResolution + 'x' + $g.CurrentVerticalResolution + ';' + "
        "$g.CurrentRefreshRate + ';' + $g.VideoProcessor + ';' + $g.Status) }; "
        "$lines -join '##'", timeout=30)
    result = []
    if ok and out:
        for line in out.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            keys = ["name", "vram_mb", "driver_version", "driver_date",
                    "resolution", "refresh_rate", "processor", "status"]
            gpu = {}
            for i, k in enumerate(keys):
                gpu[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
            result.append(gpu)
    return result


# ==================== 主板 / BIOS ====================

def get_motherboard_info() -> dict:
    """主板与 BIOS 信息"""
    ok, out = run_ps(
        "$bb = Get-CimInstance Win32_BaseBoard; "
        "$bio = Get-CimInstance Win32_BIOS; "
        "$bb.Manufacturer + '|' + $bb.Product + '|' + $bb.Version + '|' + "
        "$bb.SerialNumber + '|' + $bio.Manufacturer + '|' + $bio.SMBIOSBIOSVersion + '|' + "
        "($bio.ReleaseDate).ToString('yyyy-MM-dd') + '|' + $bio.SerialNumber", timeout=30)
    d = {}
    if ok and out:
        parts = out.split("|")
        keys = ["board_mfr", "board_model", "board_version", "board_serial",
                "bios_mfr", "bios_version", "bios_date", "bios_serial"]
        for i, k in enumerate(keys):
            d[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
    return d


# ==================== 存储 ====================

def get_storage_info() -> list:
    """物理磁盘信息列表"""
    ok, out = run_ps(
        "$disks = Get-CimInstance Win32_DiskDrive; "
        "$lines = @(); foreach($d in $disks) { "
        "$lines += ($d.Model + ';' + [math]::Round($d.Size/1GB,0) + ';' + "
        "$d.InterfaceType + ';' + $d.MediaType + ';' + $d.SerialNumber + ';' + "
        "$d.FirmwareRevision + ';' + $d.Partitions + ';' + $d.Status + ';' + "
        "$d.Size) }; "
        "$lines -join '##'", timeout=30)
    result = []
    if ok and out:
        for line in out.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            keys = ["model", "size_gb", "interface", "media_type", "serial",
                    "firmware", "partitions", "status", "size_bytes"]
            disk = {}
            for i, k in enumerate(keys):
                disk[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
            result.append(disk)
    return result


def get_disk_overview() -> str:
    """各分区空间概览"""
    lines = []
    bitmask = kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if not (bitmask >> i) & 1:
            continue
        root = f"{letter}:\\"
        try:
            total = ctypes.c_uint64()
            free = ctypes.c_uint64()
            if kernel32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), None,
                                            ctypes.byref(total), ctypes.byref(free)):
                used = total.value - free.value
                pct = used * 100 // total.value if total.value else 0
                lines.append(f"{root:<4} 总 {fmt_size(total.value):>10} | 已用 {fmt_size(used):>10} | "
                             f"可用 {fmt_size(free.value):>10} | {pct}%")
        except Exception:
            continue
    return "\n".join(lines) if lines else "未检测到磁盘"


# ==================== 网络 ====================

def get_network_info() -> list:
    """网络适配器信息列表"""
    ok, out = run_ps(
        "$adapters = Get-CimInstance Win32_NetworkAdapterConfiguration | "
        "Where-Object {$_.IPEnabled -eq $true}; "
        "$lines = @(); foreach($a in $adapters) { "
        "$mac = $a.MACAddress; "
        "$ip = ($a.IPAddress -join ', '); "
        "$subnet = ($a.IPSubnet -join ', '); "
        "$gw = ($a.DefaultIPGateway -join ', '); "
        "$dns = ($a.DNSServerSearchOrder -join ', '); "
        "$dhcp = $a.DHCPEnabled; "
        "$desc = $a.Description; "
        "$lines += ($desc + ';' + $ip + ';' + $mac + ';' + $gw + ';' + $dns + ';' + $subnet + ';' + $dhcp) }; "
        "$lines -join '##'", timeout=30)
    result = []
    if ok and out:
        for line in out.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            keys = ["description", "ip", "mac", "gateway", "dns", "subnet", "dhcp"]
            adapter = {}
            for i, k in enumerate(keys):
                adapter[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
            result.append(adapter)
    return result


# ==================== 电池 ====================

def get_battery_info() -> dict:
    """电池信息（无电池返回空 dict）"""
    ok, out = run_ps(
        "$bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue; "
        "if($bat) { $bat.EstimatedChargeRemaining.ToString() + '|' + "
        "$bat.BatteryStatus.ToString() + '|' + $bat.EstimatedRunTime.ToString() } "
        "else { 'NONE' }", timeout=15)
    d = {}
    if ok and out and out.strip() != "NONE":
        parts = out.strip().split("|")
        try:
            d["charge"] = parts[0].strip() + "%" if parts[0].strip() else "—"
        except (IndexError, ValueError):
            d["charge"] = "—"
        # 电池状态码：1=放电, 2=充电中, 3=已充满, 4=低电, 5=危险
        status_map = {"1": "放电中", "2": "充电中", "3": "已充满",
                      "4": "低电量", "5": "危险", "6": "充电中", "7": "未充电"}
        try:
            d["status"] = status_map.get(parts[1].strip(), "未知")
        except IndexError:
            d["status"] = "未知"
        try:
            mins = int(parts[2].strip())
            if mins > 0 and mins < 9999:
                d["remaining"] = f"{mins // 60} 小时 {mins % 60} 分钟"
            else:
                d["remaining"] = "—"
        except (IndexError, ValueError):
            d["remaining"] = "—"
    return d


# ==================== 显示器 ====================

class _DEVMODE(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", ctypes.c_ushort),
        ("dmDriverVersion", ctypes.c_ushort),
        ("dmSize", ctypes.c_ushort),
        ("dmDriverExtra", ctypes.c_ushort),
        ("dmFields", ctypes.c_uint),
        ("dmOrientation", ctypes.c_short),
        ("dmPaperSize", ctypes.c_short),
        ("dmPaperLength", ctypes.c_short),
        ("dmPaperWidth", ctypes.c_short),
        ("dmScale", ctypes.c_short),
        ("dmCopies", ctypes.c_short),
        ("dmDefaultSource", ctypes.c_short),
        ("dmPrintQuality", ctypes.c_short),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", ctypes.c_ushort),
        ("dmBitsPerPel", ctypes.c_uint),
        ("dmPelsWidth", ctypes.c_uint),
        ("dmPelsHeight", ctypes.c_uint),
        ("dmDisplayFlags", ctypes.c_uint),
        ("dmDisplayFrequency", ctypes.c_uint),
        ("dmICMMethod", ctypes.c_uint),
        ("dmICMIntent", ctypes.c_uint),
        ("dmMediaType", ctypes.c_uint),
        ("dmDitherType", ctypes.c_uint),
        ("dmReserved1", ctypes.c_uint),
        ("dmReserved2", ctypes.c_uint),
        ("dmPanningWidth", ctypes.c_uint),
        ("dmPanningHeight", ctypes.c_uint),
    ]


def _display_detail(device):
    """EnumDisplaySettings 取真实分辨率 / 刷新率 / 色深"""
    try:
        user32 = ctypes.WinDLL("user32")
        user32.EnumDisplaySettingsW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint,
                                                ctypes.c_void_p]
        user32.EnumDisplaySettingsW.restype = ctypes.c_bool
        dm = _DEVMODE()
        dm.dmSize = ctypes.sizeof(_DEVMODE)
        if not user32.EnumDisplaySettingsW(device, -1, ctypes.byref(dm)):
            return None
        return {
            "phys_res": f"{dm.dmPelsWidth}x{dm.dmPelsHeight}",
            "refresh": f"{dm.dmDisplayFrequency}",
            "bits": f"{dm.dmBitsPerPel}",
        }
    except Exception:
        return None


def get_display_info() -> list:
    """显示器信息"""
    ok, out = run_ps(
        r"$monitors = Get-CimInstance WmiMonitorBasicDisplayParameters -Namespace root\wmi -ErrorAction SilentlyContinue; "
        r"$names = Get-CimInstance WmiMonitorID -Namespace root\wmi -ErrorAction SilentlyContinue; "
        "$lines = @(); "
        "$i = 0; "
        "foreach($m in $monitors) { "
        "$n = if($names[$i]) { [System.Text.Encoding]::ASCII.GetString($names[$i].UserFriendlyName -ne 0) } else { 'Unknown' }; "
        "$lines += ($n + ';' + $m.InstanceName + ';' + $m.MaxHorizontalImageSize + 'x' + $m.MaxVerticalImageSize) }; "
        "$lines -join '##'", timeout=15)
    result = []
    if ok and out:
        for line in out.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            d = {
                "name": parts[0].strip() if len(parts) > 0 and parts[0].strip() else "—",
                "instance": parts[1].strip() if len(parts) > 1 and parts[1].strip() else "—",
                "size": parts[2].strip() if len(parts) > 2 and parts[2].strip() else "—",
            }
            result.append(d)
    # 补充当前分辨率（先 SetProcessDPIAware，否则 Bounds 返回缩放后的虚化像素，如 2560x1600 显示成 1707x1067）
    ok2, res = run_ps(
        "Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public class KuuDpi { [DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware(); }'; "
        "[KuuDpi]::SetProcessDPIAware() | Out-Null; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$screens = [System.Windows.Forms.Screen]::AllScreens; "
        "$lines = @(); foreach($s in $screens) { "
        "$lines += ($s.DeviceName + ';' + $s.Bounds.Width + 'x' + $s.Bounds.Height + ';' + "
        "$s.Bounds.X + ',' + $s.Bounds.Y + ';' + $s.Primary) }; "
        "$lines -join '##'", timeout=15)
    if ok2 and res:
        screens = []
        for line in res.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            screens.append({
                "device": parts[0].strip() if len(parts) > 0 else "—",
                "resolution": parts[1].strip() if len(parts) > 1 else "—",
                "position": parts[2].strip() if len(parts) > 2 else "—",
                "primary": parts[3].strip() if len(parts) > 3 else "—",
            })
        if screens:
            for s in screens:
                detail = _display_detail(s.get("device"))
                if detail:
                    s.update(detail)
            return screens
    return result


# ==================== 声卡 ====================

def get_sound_info() -> list:
    """声卡 / 音频设备"""
    ok, out = run_ps(
        r"$d = Get-CimInstance Win32_SoundDevice -ErrorAction SilentlyContinue; "
        r"$lines = @(); foreach($s in $d) { "
        r"$lines += ($s.Manufacturer + ';' + $s.Name + ';' + $s.Status) }; "
        r"$lines -join '##'", timeout=15)
    result = []
    if ok and out:
        for line in out.split("##"):
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            result.append({
                "manufacturer": parts[0].strip() if len(parts) > 0 else "—",
                "name": parts[1].strip() if len(parts) > 1 else "—",
                "status": parts[2].strip() if len(parts) > 2 else "—",
            })
    return result


# ==================== 运行状态 ====================

_cpu_last = None  # 上次 GetSystemTimes 采样 (idle, kernel, user)
_pdh = None       # pdh.dll 句柄
_pdh_query = None
_pdh_counter = None
_pdh_lock = threading.Lock()  # PDH 句柄非线程安全，须加锁


def _pdh_init() -> bool:
    """初始化 PDH 性能计数器（任务管理器同源），成功返回 True"""
    global _pdh, _pdh_query, _pdh_counter
    try:
        from ctypes import wintypes
        pdh = ctypes.WinDLL("pdh")
        q = ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0:
            return False
        c = ctypes.c_void_p()
        if pdh.PdhAddEnglishCounterW(q, r"\Processor(_Total)\% Processor Time",
                                     0, ctypes.byref(c)) != 0:
            return False
        pdh.PdhCollectQueryData(q)  # 建立基线
        _pdh, _pdh_query, _pdh_counter = pdh, q, c
        return True
    except Exception:
        return False


def _cpu_usage_system_times() -> float:
    """GetSystemTimes 时间差采样（物理机准确，虚拟机可能失真）"""
    global _cpu_last

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                    ("dwHighDateTime", ctypes.c_uint32)]

    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not kernel32.GetSystemTimes(ctypes.byref(idle),
                                   ctypes.byref(kernel),
                                   ctypes.byref(user)):
        return 0.0
    i = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
    k = (kernel.dwHighDateTime << 32) | kernel.dwLowDateTime
    u = (user.dwHighDateTime << 32) | user.dwLowDateTime
    if _cpu_last is None:
        _cpu_last = (i, k, u)
        return 0.0
    li, lk, lu = _cpu_last
    _cpu_last = (i, k, u)
    busy = (k - lk) + (u - lu)
    total = busy + (i - li)
    if total <= 0:
        return 0.0
    return max(0.0, min(100.0, busy * 100.0 / total))


def get_cpu_usage() -> float:
    """CPU 利用率（%）：PDH 性能计数器优先（任务管理器同源），失败回退 GetSystemTimes。
    支持多线程并发调用（内部加锁，PDH 句柄非线程安全）。"""
    global _pdh_query
    with _pdh_lock:
        if _pdh_query is None:
            if not _pdh_init():
                return _cpu_usage_system_times()
        try:
            from ctypes import wintypes
            if _pdh.PdhCollectQueryData(_pdh_query) != 0:
                return 0.0

            class PDH_FMT_COUNTERVALUE(ctypes.Structure):
                _fields_ = [("CStatus", wintypes.DWORD),
                            ("doubleValue", ctypes.c_double)]

            val = PDH_FMT_COUNTERVALUE()
            if _pdh.PdhGetFormattedCounterValue(_pdh_counter, 0x00000200,
                                                None, ctypes.byref(val)) != 0:
                return 0.0
            v = val.doubleValue
            return max(0.0, min(100.0, v))
        except Exception:
            return _cpu_usage_system_times()


def get_runtime_status() -> dict:
    """运行状态：CPU 负载、内存、开机时长"""
    cpu = f"{get_cpu_usage():.0f}%"

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(st))

    uptime_ms = kernel32.GetTickCount64()
    hours, rem = divmod(uptime_ms // 1000, 3600)
    mins = rem // 60
    return {
        "cpu": cpu,
        "mem_load": f"{st.dwMemoryLoad}%",
        "mem_total": fmt_size(st.ullTotalPhys),
        "mem_avail": fmt_size(st.ullAvailPhys),
        "mem_used": fmt_size(st.ullTotalPhys - st.ullAvailPhys),
        "uptime": f"{hours} 小时 {mins} 分钟",
        "pagefile_total": fmt_size(st.ullTotalPageFile),
        "pagefile_avail": fmt_size(st.ullAvailPageFile),
        "pagefile_used": fmt_size(st.ullTotalPageFile - st.ullAvailPageFile),
        "pagefile_pct": round((st.ullTotalPageFile - st.ullAvailPageFile) * 100 / st.ullTotalPageFile) if st.ullTotalPageFile else 0,
    }


# ==================== CPU 温度 ====================

def get_cpu_temp() -> float | None:
    """获取 CPU 温度（°C），不可用时返回 None。
    优先用性能计数器（不需 root/wmi 权限），备用 MSAcpi → OpenHardwareMonitor。
    """
    # 方案1: 性能计数器 Win32_PerfRawData_Counters_ThermalZoneInformation
    ok, out = run_ps(
        "try { $c = Get-CimInstance Win32_PerfRawData_Counters_ThermalZoneInformation "
        "-ErrorAction Stop | Sort-Object HighPrecisionTemperature -Descending | "
        "Select-Object -First 1 -ExpandProperty HighPrecisionTemperature; $c } "
        "catch { '' }", timeout=15)
    if ok and out.strip():
        try:
            temp = float(out.strip()) / 10.0 - 273.15
            if 0 < temp < 150:
                return round(temp, 1)
        except ValueError:
            pass
    # 方案2: MSAcpi_ThermalZoneTemperature
    ok, out = run_ps(
        "try { (Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature "
        "-ErrorAction Stop | Sort-Object CurrentTemperature -Descending | "
        "Select-Object -First 1 -ExpandProperty CurrentTemperature) } catch { '' }", timeout=15)
    if ok and out.strip():
        try:
            temp = float(out.strip()) / 10.0 - 273.15
            if 0 < temp < 150:
                return round(temp, 1)
        except ValueError:
            pass
    # 方案3: OpenHardwareMonitor / LibreHardwareMonitor
    for ns in ["root/OpenHardwareMonitor", "root/LibreHardwareMonitor"]:
        ok, out = run_ps(
            f"try {{ (Get-CimInstance -Namespace {ns} -ClassName Sensor "
            "-ErrorAction Stop | Where-Object {{$_.SensorType -eq 'Temperature' -and "
            "$_.Parent -like '*cpu*'}} | Sort-Object Value -Descending | "
            "Select-Object -First 1 -ExpandProperty Value) }} catch {{ '' }}", timeout=15)
        if ok and out.strip():
            try:
                temp = float(out.strip())
                if 0 < temp < 150:
                    return round(temp, 1)
            except ValueError:
                pass
    return None


# ==================== 进程 / 线程数 ====================

def get_process_count() -> dict:
    """进程数和线程数"""
    ok, out = run_ps(
        "$procs = Get-Process; "
        "$procs.Count.ToString() + '|' + "
        "($procs.Threads | Measure-Object | Select-Object -ExpandProperty Count).ToString()",
        timeout=15)
    d = {"processes": "—", "threads": "—"}
    if ok and out:
        parts = out.strip().split("|")
        if len(parts) >= 1 and parts[0].strip():
            d["processes"] = parts[0].strip()
        if len(parts) >= 2 and parts[1].strip():
            d["threads"] = parts[1].strip()
    return d


# ==================== 磁盘分区（结构化） ====================

def get_disk_usage_list() -> list:
    """各分区空间使用情况列表（结构化数据，供仪表盘进度条使用）

    额外附带 label 字段（卷标，如"系统"/"数据"），便于界面显示可读名称。
    """
    labels = get_volume_labels()
    result = []
    bitmask = kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if not (bitmask >> i) & 1:
            continue
        root = f"{letter}:\\"
        try:
            total = ctypes.c_uint64()
            free = ctypes.c_uint64()
            if kernel32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), None,
                                            ctypes.byref(total), ctypes.byref(free)):
                used = total.value - free.value
                pct = used * 100 // total.value if total.value else 0
                result.append({
                    "letter": root,
                    "label": labels.get(letter, ""),
                    "total": fmt_size(total.value),
                    "used": fmt_size(used),
                    "free": fmt_size(free.value),
                    "pct": pct,
                })
        except Exception:
            continue
    return result


def get_volume_labels() -> dict:
    """读取各本地磁盘的卷标，返回 {"C": "系统", "D": "数据", ...}

    卷标可能为空（未命名分区），此时对应值为空字符串。
    """
    ok, out = run_ps(
        "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | "
        "ForEach-Object { $_.DeviceID + '|' + $_.VolumeName }", timeout=15)
    d = {}
    if ok and out:
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            k, _, v = line.partition("|")
            k = k.strip().rstrip(":").upper()
            if k:
                d[k] = (v or "").strip()
    return d


def get_network_rate() -> dict:
    """当前网络上传 / 下载速率（字节每秒）。

    数据源为性能计数器 Win32_PerfFormattedData_Tcpip_NetworkInterface，
    其 BytesReceivedPersec / BytesSentPersec 已由系统算好每秒速率，
    无需自行间隔采样两次。

    返回: {"down": float|None, "up": float|None}
    """
    ok, out = run_ps(
        "$n = Get-CimInstance Win32_PerfFormattedData_Tcpip_NetworkInterface | "
        "Where-Object { $_.Name -notmatch 'Loopback|isatap|Teredo|Pseudo' } | "
        "Sort-Object BytesTotalPersec -Descending | Select-Object -First 1; "
        "if ($n) { $n.BytesReceivedPersec.ToString() + '|' + "
        "$n.BytesSentPersec.ToString() } else { 'NONE' }", timeout=30)
    d = {"down": None, "up": None}
    if ok and out and out.strip() and out.strip() != "NONE":
        parts = out.strip().split("|")
        try:
            d["down"] = float(parts[0].strip())
            d["up"] = float(parts[1].strip())
        except (ValueError, IndexError):
            pass
    return d


def fmt_rate(bytes_per_sec) -> str:
    """字节/秒 -> 可读速率文本"""
    try:
        v = float(bytes_per_sec)
    except (TypeError, ValueError):
        return "—"
    if v >= 1024 ** 2:
        return f"{v / 1024 ** 2:.1f} MB/s"
    if v >= 1024:
        return f"{v / 1024:.0f} KB/s"
    return f"{v:.0f} B/s"


# ==================== 快速网络状态 ====================

def get_network_quick() -> dict:
    """快速获取活动网络适配器信息"""
    ok, out = run_ps(
        "$a = Get-CimInstance Win32_NetworkAdapterConfiguration | "
        "Where-Object {$_.IPEnabled -eq $true} | Select-Object -First 1; "
        "if($a) { $a.Description + '|' + ($a.IPAddress -join ', ') + '|' + "
        "$a.MACAddress + '|' + ($a.DefaultIPGateway -join ', ') + '|' + "
        "($a.DNSServerSearchOrder -join ', ') } else { 'NONE' }", timeout=15)
    d = {}
    if ok and out and out.strip() != "NONE":
        parts = out.strip().split("|")
        keys = ["description", "ip", "mac", "gateway", "dns"]
        for i, k in enumerate(keys):
            d[k] = parts[i].strip() if i < len(parts) and parts[i].strip() else "—"
    return d


# ==================== CPU 频率（快速） ====================

def get_cpu_freq() -> str:
    """获取 CPU 当前频率（MHz）"""
    ok, out = run_ps(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1).CurrentClockSpeed",
        timeout=15)
    if ok and out and out.strip():
        try:
            return f"{int(out.strip())} MHz"
        except ValueError:
            pass
    return "—"


# ==================== 开机时间 ====================

def get_boot_time() -> str:
    """获取上次开机时间"""
    ok, out = run_ps(
        "(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss')",
        timeout=15)
    if ok and out:
        return out.strip()
    return "—"


# ==================== 汇总：完整硬件信息文本 ====================

def get_hardware_info() -> str:
    """完整硬件信息汇总文本（向后兼容旧调用）"""
    lines = []

    # 系统概览
    os_info = get_os_info()
    lines.append("━━━━━━ 系统概览 ━━━━━━")
    lines.append(f"  操作系统: {os_info.get('caption', '—')} {os_info.get('arch', '')}")
    lines.append(f"  版本号:   {os_info.get('version', '—')} (Build {os_info.get('build', '—')})")
    lines.append(f"  计算机名: {os_info.get('manufacturer', '—')} {os_info.get('model', '—')}")
    lines.append(f"  安装日期: {os_info.get('install_date', '—')}")
    lines.append(f"  当前用户: {os_info.get('user', '—')}")
    lines.append("")

    # CPU
    cpu = get_cpu_info()
    lines.append("━━━━━━ CPU 处理器 ━━━━━━")
    lines.append(f"  型号:     {cpu.get('name', '—')}")
    lines.append(f"  制造商:   {cpu.get('manufacturer', '—')}")
    lines.append(f"  核心/线程: {cpu.get('cores', '—')} 核 / {cpu.get('threads', '—')} 线程")
    lines.append(f"  主频:     {cpu.get('max_freq', '—')} MHz (当前 {cpu.get('cur_freq', '—')} MHz)")
    lines.append(f"  L2 缓存:  {cpu.get('l2_cache', '—')} KB")
    lines.append(f"  L3 缓存:  {cpu.get('l3_cache', '—')} KB")
    lines.append(f"  插槽:     {cpu.get('socket', '—')}")
    lines.append(f"  虚拟化:   {'支持' if cpu.get('virt') == 'True' else '不支持' if cpu.get('virt') == 'False' else cpu.get('virt', '—')}")
    lines.append(f"  负载:     {cpu.get('load', '—')}%")
    lines.append("")

    # 内存
    mem = get_memory_info()
    lines.append("━━━━━━ 内存 ━━━━━━")
    lines.append(f"  总容量:   {fmt_size(mem.get('total', 0))} ({len(mem.get('slots', []))} 条)")
    for i, stick in enumerate(mem.get("slots", [])):
        cap = fmt_size(int(stick.get("capacity", 0))) if stick.get("capacity", "—").isdigit() else stick.get("capacity", "—")
        lines.append(f"  插槽 {i+1}:   {cap}  {stick.get('speed', '—')}MHz  "
                     f"{stick.get('ddr_type', '—')}  {stick.get('manufacturer', '—')}  {stick.get('part_number', '—')}")
    lines.append("")

    # 显卡
    gpus = get_gpu_info()
    lines.append("━━━━━━ 显卡 ━━━━━━")
    if gpus:
        for gpu in gpus:
            lines.append(f"  {gpu.get('name', '—')}")
            vram = f"{gpu.get('vram_mb', '—')} MB" if gpu.get("vram_mb", "—") != "—" else "—"
            lines.append(f"    显存:     {vram}")
            lines.append(f"    驱动:     {gpu.get('driver_version', '—')} ({gpu.get('driver_date', '—')})")
            res = gpu.get('resolution', '—')
            if res and res != "x" and "x" in res:
                lines.append(f"    分辨率:   {res} @ {gpu.get('refresh_rate', '—')}Hz")
            else:
                lines.append(f"    分辨率:   未连接显示器")
            lines.append(f"    状态:     {gpu.get('status', '—')}")
    else:
        lines.append("  未检测到显卡")
    lines.append("")

    # 主板/BIOS
    mb = get_motherboard_info()
    lines.append("━━━━━━ 主板 / BIOS ━━━━━━")
    lines.append(f"  主板:     {mb.get('board_mfr', '—')} {mb.get('board_model', '—')} (v{mb.get('board_version', '—')})")
    lines.append(f"  主板序列: {mb.get('board_serial', '—')}")
    lines.append(f"  BIOS:     {mb.get('bios_mfr', '—')} {mb.get('bios_version', '—')}")
    lines.append(f"  BIOS 日期: {mb.get('bios_date', '—')}")
    lines.append("")

    # 存储
    disks = get_storage_info()
    lines.append("━━━━━━ 存储设备 ━━━━━━")
    if disks:
        for disk in disks:
            lines.append(f"  {disk.get('model', '—')}")
            lines.append(f"    容量:     {disk.get('size_gb', '—')} GB")
            lines.append(f"    接口:     {disk.get('interface', '—')}  类型: {disk.get('media_type', '—')}")
            lines.append(f"    序列号:   {disk.get('serial', '—')}")
            lines.append(f"    分区数:   {disk.get('partitions', '—')}  状态: {disk.get('status', '—')}")
    else:
        lines.append("  未检测到磁盘")
    lines.append("")

    # 网络
    nets = get_network_info()
    lines.append("━━━━━━ 网络适配器 ━━━━━━")
    if nets:
        for net in nets:
            lines.append(f"  {net.get('description', '—')}")
            lines.append(f"    IP:       {net.get('ip', '—')}")
            lines.append(f"    MAC:      {net.get('mac', '—')}")
            lines.append(f"    网关:     {net.get('gateway', '—')}")
            lines.append(f"    DNS:      {net.get('dns', '—')}")
            lines.append(f"    DHCP:     {'是' if net.get('dhcp') == 'True' else '否' if net.get('dhcp') == 'False' else net.get('dhcp', '—')}")
    else:
        lines.append("  未检测到活动网络适配器")
    lines.append("")

    # 电池
    bat = get_battery_info()
    if bat:
        lines.append("━━━━━━ 电池 ━━━━━━")
        lines.append(f"  电量:     {bat.get('charge', '—')}  状态: {bat.get('status', '—')}")
        lines.append(f"  预计剩余: {bat.get('remaining', '—')}")
        lines.append("")

    # 显示器
    displays = get_display_info()
    if displays:
        lines.append("━━━━━━ 显示器 ━━━━━━")
        for dp in displays:
            name = dp.get("device", dp.get("name", "—"))
            res = dp.get("resolution", dp.get("size", "—"))
            primary = " (主)" if dp.get("primary") == "True" else ""
            lines.append(f"  {name}{primary}: {res}")
        lines.append("")

    # 磁盘分区概览
    lines.append("━━━━━━ 磁盘分区 ━━━━━━")
    lines.append(get_disk_overview())

    return "\n".join(lines)


# ==================== 存储设备温度 ====================

def get_storage_temp() -> dict:
    """获取物理磁盘（NVMe/SATA）温度。

    数据源（两级回退）：
      1. Get-PhysicalDisk | Get-StorageReliabilityCounter —— NVMe 准确；
      2. root\\wmi 的 MSStorageDriver_ATAPISmartData —— 解析 SATA/ATA 的
         SMART 温度属性（194/190），弥补 SATA/RAID 盘在计数器里返回 0
         的问题。

    温度未上报（固件/驱动不支持、虚拟磁盘）统一记为 None，而不是 0，
    避免界面把「不支持」误显示成 0°C。

    返回:
        {"items": [{"name","media","bus","temp","temp_max"}, ...],
         "max": 最高的一个温度值，取不到为 None}
        完全取不到时 items 为空列表。
    """
    ok, out = run_ps(
        "$smart = @{}; "
        "Get-CimInstance -Namespace root/wmi -ClassName MSStorageDriver_ATAPISmartData "
        "-ErrorAction SilentlyContinue | ForEach-Object { "
        "  $b = $_.VendorSpecific; $t = -1; "
        "  if ($b -and $b.Length -ge 512) { "
        "    for ($i = 2; $i -le 490; $i += 12) { "
        "      $id = $b[$i]; "
        "      if ($id -eq 194 -or $id -eq 190) { $v = $b[$i+5]; "
        "        if ($v -gt 0 -and $v -lt 150) { $t = $v; break } } } } "
        "  if ($t -gt 0) { $smart[$_.InstanceName] = $t } }; "
        "Get-PhysicalDisk | ForEach-Object { "
        "  $c = $_ | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue; "
        "  $t = if ($c) { $c.Temperature } else { '' }; "
        "  $x = if ($c) { $c.TemperatureMax } else { '' }; "
        "  $sm = ''; $fn = $_.FriendlyName; "
        "  if (($t -eq '' -or [int]$t -le 0) -and $smart.Count -gt 0) { "
        "    $fnNorm = ($fn -replace '[^A-Za-z0-9]', '').ToLower(); "
        "    foreach ($k in $smart.Keys) { "
        "      $m = $k; $di = $m.IndexOf('Disk'); "
        "      if ($di -ge 0) { $m = $m.Substring($di + 4) }; "
        "      $bs = $m.IndexOf('\\'); "
        "      if ($bs -ge 0) { $m = $m.Substring(0, $bs) }; "
        "      $mNorm = ($m -replace '[^A-Za-z0-9]', '').ToLower(); "
        "      if ($mNorm.Length -ge 4 -and $fnNorm.Contains($mNorm)) { $sm = $smart[$k]; break } } }; "
        "  $_.FriendlyName + ';' + $_.MediaType + ';' + $_.BusType + ';' + $t + ';' + $x + ';' + $sm "
        "}", timeout=25)
    items = []
    if ok and out:
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(";")
            if len(parts) < 3:
                continue

            def _num(v):
                try:
                    n = int(float(str(v).strip()))
                    return n if n > 0 else None     # <=0 视为未上报
                except (TypeError, ValueError):
                    return None

            rel = _num(parts[3]) if len(parts) > 3 else None
            smt = _num(parts[5]) if len(parts) > 5 else None
            items.append({
                "name": parts[0].strip(),
                "media": parts[1].strip(),
                "bus": parts[2].strip(),
                "temp": rel if rel is not None else smt,
                "temp_max": _num(parts[4]) if len(parts) > 4 else None,
            })
    temps = [i["temp"] for i in items if i["temp"] is not None]
    return {"items": items, "max": max(temps) if temps else None}


# ==================== 内存温度 ====================

_LHM_NS = None          # 可用的硬件监控命名空间，None 表示未检测到
_LHM_CHECKED = False


def get_board_temp() -> float | None:
    """获取主板温度（°C），不可用时返回 None。

    数据源：WMI MSAcpi_ThermalZoneTemperature（ACPI 热区，系统自带接口，
    无需第三方工具）。多热区取最高值。热区通常贴近主板/供电区，
    读数普遍高于机箱环温。
    """
    ok, out = run_ps(
        "try { (Get-CimInstance -Namespace root/wmi -ClassName "
        "MSAcpi_ThermalZoneTemperature -ErrorAction Stop | "
        "Sort-Object CurrentTemperature -Descending | "
        "Select-Object -First 1 -ExpandProperty CurrentTemperature) "
        "} catch { '' }", timeout=15)
    if ok and (out or "").strip():
        try:
            v = float(out.strip()) / 10.0 - 273.15
            if 0 < v < 150:
                return round(v, 1)
        except ValueError:
            pass
    return None


def get_memory_temp() -> float | None:
    """获取内存温度（°C），不可用时返回 None。

    说明：DDR5 内存条自带 SPD 温度传感器，但 Windows 未提供通用读取接口，
    ACPI 热区通常也不包含内存。因此只能借助第三方硬件监控工具的内核驱动，
    通过其 WMI 命名空间读取。

    支持的来源（任装其一即可）：
      - LibreHardwareMonitor（推荐，仍在维护）
      - OpenHardwareMonitor

    两者均未安装时返回 None。检测结果会缓存，避免每次都启动 PowerShell。
    """
    global _LHM_NS, _LHM_CHECKED

    if not _LHM_CHECKED:
        _LHM_CHECKED = True
        for ns in ("root/LibreHardwareMonitor", "root/OpenHardwareMonitor"):
            ok, out = run_ps(
                f"try {{ (Get-CimInstance -Namespace {ns} -ClassName Sensor "
                f"-ErrorAction Stop | Measure-Object).Count }} catch {{ 'NO' }}",
                timeout=15)
            if ok and (out or "").strip().isdigit():
                _LHM_NS = ns
                break

    if not _LHM_NS:
        return None

    ok, out = run_ps(
        f"try {{ Get-CimInstance -Namespace {_LHM_NS} -ClassName Sensor "
        f"-ErrorAction Stop | Where-Object {{ $_.SensorType -eq 'Temperature' -and "
        f"$_.Name -match 'Memory|DIMM' }} | Sort-Object Value -Descending | "
        f"Select-Object -First 1 -ExpandProperty Value }} catch {{ '' }}", timeout=15)
    if ok and (out or "").strip():
        try:
            v = float(out.strip())
            if 0 < v < 150:
                return round(v, 1)
        except ValueError:
            pass
    return None
