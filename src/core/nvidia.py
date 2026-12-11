# -*- coding: utf-8 -*-
"""NVIDIA 优化：检测监控、电源管理、服务控制、驱动管理、nvidia-smi 高级控制、注册表深度优化、Profile Inspector"""
import os
import shutil
import winreg
from core.utils import run_cmd, run_ps, reg_set, reg_get, app_root
from core import backup

TOOLSDIR = os.path.join(app_root(), "tools")
INSPECTOR = os.path.join(TOOLSDIR, "nvidiaProfileInspector.exe")
GPU_CLASS_KEY = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
NV_KEY = r"SOFTWARE\NVIDIA Corporation\Global"


def _get_smi():
    """返回 nvidia-smi 路径，不存在则 None"""
    smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    return smi if os.path.exists(smi) else None


# ==================== GPU 检测与监控 ====================

def detect_gpu():
    """检测 NVIDIA GPU，返回 (存在?, 信息)"""
    ok, out = run_ps(
        "Get-CimInstance Win32_VideoController | Where-Object {$_.Name -match 'NVIDIA'} | "
        "Select-Object Name,DriverVersion,AdapterRAM,VideoProcessor | ConvertTo-Json -Compress", timeout=30)
    if ok and out and "NVIDIA" in out:
        return True, out
    if _get_smi():
        return True, '{"Name":"NVIDIA (via nvidia-smi)"}'
    return False, "未检测到 NVIDIA 显卡"


def gpu_metrics() -> dict | None:
    """通过 nvidia-smi 读取结构化 GPU 数据，无 N 卡返回 None。
    返回: {name, utilization, temperature, mem_used, mem_total, driver, power_draw, fan_speed, clock_gpu, clock_mem}
    """
    smi = _get_smi()
    if not smi:
        return None
    ok, out = run_cmd(
        f'"{smi}" --query-gpu=name,temperature.gpu,utilization.gpu,'
        f'memory.used,memory.total,driver_version,'
        f'power.draw,fan.speed,clocks.gr,clocks.mem '
        f'--format=csv,noheader,nounits')
    if not ok or not out.strip():
        return None
    parts = [p.strip() for p in out.strip().splitlines()[0].split(",")]
    try:
        return {
            "name": parts[0],
            "temperature": int(parts[1]) if len(parts) > 1 else 0,
            "utilization": int(parts[2]) if len(parts) > 2 else 0,
            "mem_used": parts[3] if len(parts) > 3 else "?",
            "mem_total": parts[4] if len(parts) > 4 else "?",
            "driver": parts[5] if len(parts) > 5 else "?",
            "power_draw": parts[6] if len(parts) > 6 and parts[6] != "[N/A]" else "?",
            "fan_speed": parts[7] if len(parts) > 7 and parts[7] != "[N/A]" else "?",
            "clock_gpu": parts[8] if len(parts) > 8 and parts[8] != "[N/A]" else "?",
            "clock_mem": parts[9] if len(parts) > 9 and parts[9] != "[N/A]" else "?",
        }
    except (ValueError, IndexError):
        return None


def gpu_status() -> str:
    """通过 nvidia-smi 读取 GPU 状态"""
    m = gpu_metrics()
    if m is None:
        return "未找到 nvidia-smi，请确认已安装 NVIDIA 驱动"
    parts = [f"{m['name']}, {m['temperature']}°C, 利用率 {m['utilization']}%"]
    parts.append(f"显存 {m['mem_used']}/{m['mem_total']}MiB")
    parts.append(f"驱动 {m['driver']}")
    if m.get("power_draw") and m["power_draw"] != "?":
        parts.append(f"功耗 {m['power_draw']}W")
    if m.get("fan_speed") and m["fan_speed"] != "?":
        parts.append(f"风扇 {m['fan_speed']}%")
    if m.get("clock_gpu") and m["clock_gpu"] != "?":
        parts.append(f"核心 {m['clock_gpu']}MHz")
    if m.get("clock_mem") and m["clock_mem"] != "?":
        parts.append(f"显存频率 {m['clock_mem']}MHz")
    return ", ".join(parts)


def get_driver_info() -> tuple:
    """获取 NVIDIA 驱动详细信息"""
    ok, out = run_ps(
        "Get-CimInstance Win32_VideoController | Where-Object {$_.Name -match 'NVIDIA'} | "
        "Select-Object Name,DriverVersion,DriverDate,@{N='VRAM_MB';E={[math]::Round($_.AdapterRAM/1MB)}} | "
        "ConvertTo-Json -Compress", timeout=20)
    if not ok or not out:
        return False, "无法获取驱动信息"
    return True, out


# ==================== 电源与性能管理 ====================

def _enum_gpu_keys():
    """枚举所有 GPU 设备注册表子键"""
    keys = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GPU_CLASS_KEY,
                            0, winreg.KEY_READ) as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                    i += 1
                    if sub.isdigit():
                        keys.append(f"{GPU_CLASS_KEY}\\{sub}")
                except OSError:
                    break
    except OSError:
        pass
    return keys


def set_max_performance() -> tuple:
    """GPU 电源管理 -> 最高性能优先（PowerMizer）"""
    applied = 0
    for full in _enum_gpu_keys():
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerEnable", 1)
        reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerLevel", 1)
        reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerLevelAC", 1)
        if ok1:
            applied += 1
    if applied:
        return True, f"已对 {applied} 个 GPU 设备设置最高性能优先（重启后完全生效）"
    return False, "未找到可设置的 GPU 设备键"


def set_adaptive_power() -> tuple:
    """GPU 电源管理 -> 自适应省电（PowerMizer Adaptive）"""
    applied = 0
    for full in _enum_gpu_keys():
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerEnable", 1)
        reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerLevel", 3)
        reg_set(winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerLevelAC", 3)
        if ok1:
            applied += 1
    if applied:
        return True, f"已对 {applied} 个 GPU 设备设置自适应省电模式"
    return False, "未找到可设置的 GPU 设备键"


def set_gpu_scheduling() -> tuple:
    """启用硬件加速 GPU 调度（HAGS，Windows 10 2004+）"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                    "HwSchMode", 2)
    if ok:
        return True, "硬件加速 GPU 调度已启用（重启后生效，可降低延迟）"
    return False, "设置失败（可能不支持此功能）"


def disable_gpu_scheduling() -> tuple:
    """关闭硬件加速 GPU 调度"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                    "HwSchMode", 1)
    if ok:
        return True, "硬件加速 GPU 调度已关闭（重启后生效）"
    return False, "设置失败"


def set_persistence_mode() -> tuple:
    """nvidia-smi 设置 Persistence Mode，避免空闲掉卡"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(f'"{smi}" -pm 1')
    return ok, "Persistence Mode 已开启" if ok else f"设置失败: {out[:100]}"


# ==================== 服务与后台控制 ====================

NV_SERVICES_ALL = {
    "NvTelemetryContainer": "NVIDIA 遥测容器",
    "NVDisplay.ContainerLocalSystem": "NVIDIA 显示容器（核心服务）",
    "NvContainerLocalSystem": "NVIDIA 网络容器（ShadowPlay 相关）",
    "NvContainerUserNetworkService": "NVIDIA 用户网络服务",
    "NvBackend": "NVIDIA 后台服务（GeForce Experience）",
    "nvcontainer": "NVIDIA 容器服务",
    "Display.nvcontainer": "NVIDIA 显示容器",
    "NetworkService": "NVIDIA 网络服务",
}


def disable_nv_telemetry() -> tuple:
    """禁用 NVIDIA 遥测服务与计划任务"""
    results = []
    ok1, _ = run_cmd("sc config NvTelemetryContainer start= disabled")
    run_cmd("net stop NvTelemetryContainer")
    results.append(f"  {'v' if ok1 else 'x'} NvTelemetry 服务已禁用")
    run_cmd(r'schtasks /change /tn "NvTmMon_NVIDIA Corporation_NvTmMon" /disable 2>nul')
    run_cmd(r'schtasks /change /tn "NvTmRep_NVIDIA Corporation_NvTmRep" /disable 2>nul')
    run_cmd(r'schtasks /change /tn "NvTmRep_NVIDIA Corporation_NvTmRep_{B2FE1952-0186-46C3-BAEC-A80AA35AC5B8}" /disable 2>nul')
    results.append("  v 遥测计划任务已处理")
    return True, "NVIDIA 遥测禁用:\n" + "\n".join(results)


def disable_nv_container():
    """禁用 NvContainer（ShadowPlay/覆盖层后台）"""
    ok1, _ = run_cmd("sc config NvContainerLocalSystem start= disabled")
    run_cmd("net stop NvContainerLocalSystem")
    if not ok1:
        return False, "NvContainer 服务设置失败（可能未安装 GeForce Experience）"
    return True, "NvContainer 已禁用（ShadowPlay/覆盖层后台关闭）"


def disable_nv_overlay() -> tuple:
    """禁用 NVIDIA 覆盖层（GeForce Experience Overlay）"""
    # 禁用覆盖层
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SYSTEM\CurrentControlSet\Services\NvContainerLocalSystem",
                     "Start", 4, winreg.REG_DWORD)
    # 禁用 GeForce Experience 覆盖层
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS",
                     "EnableOverlay", 0)
    # 禁用 Instant Replay
    ok3, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS",
                     "EnableInstantReplay", 0)
    # 停止相关服务
    run_cmd("net stop NvContainerLocalSystem 2>nul")
    return (ok1 or ok2 or ok3), "NVIDIA 覆盖层已禁用（ShadowPlay/Instant Replay/录制关闭）"


def disable_nv_backend() -> tuple:
    """禁用 NVIDIA 后台服务（GeForce Experience 后台进程）"""
    ok1, _ = run_cmd("sc config NvBackend start= disabled")
    run_cmd("net stop NvBackend 2>nul")
    # 禁止 GeForce Experience 开机启动
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Run",
                     "NvBackend", "", winreg.REG_SZ)
    return (ok1 or ok2), "NVIDIA 后台服务已禁用（GeForce Experience 自启动关闭）"


def disable_geforce_experience() -> tuple:
    """禁用 GeForce Experience（不影响驱动功能）"""
    # 停止 GeForce Experience 服务
    for svc in ["NvBackend", "GfExperienceService"]:
        run_cmd(f"sc config {svc} start= disabled 2>nul")
        run_cmd(f"net stop {svc} 2>nul")
    # 禁止开机启动
    gfe_path = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                            r"NVIDIA Corporation\NVIDIA GeForce Experience\NVIDIA GeForce Experience.exe")
    if os.path.exists(gfe_path):
        try:
            os.rename(gfe_path, gfe_path + ".bak")
            return True, "GeForce Experience 已禁用（重命名为 .bak，恢复请改回原名）"
        except OSError:
            pass
    return True, "GeForce Experience 服务已禁用（如已运行需手动关闭进程）"


def list_nv_services() -> tuple:
    """列出所有 NVIDIA 服务及其状态"""
    ok, out = run_ps(
        "Get-Service | Where-Object {$_.Name -match 'Nv|NVIDIA'} | "
        "Select-Object Name,Status,StartType | ConvertTo-Json -Compress", timeout=15)
    if not ok or not out:
        return False, "无法获取 NVIDIA 服务列表"
    return True, out


def restore_nv_services() -> tuple:
    """恢复所有 NVIDIA 服务为自动启动"""
    restored = 0
    for svc in NV_SERVICES_ALL:
        ok, _ = run_cmd(f"sc config {svc} start= auto 2>nul")
        if ok:
            run_cmd(f"net start {svc} 2>nul")
            restored += 1
    return True, f"已恢复 {restored} 个 NVIDIA 服务为自动启动"


# ==================== 驱动管理 ====================

def disable_driver_updates() -> tuple:
    """禁止 Windows Update 自动更新 NVIDIA 驱动"""
    # 方法1: 组策略注册表
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate",
                     "ExcludeWUDriversInQualityUpdate", 1)
    # 方法2: 设备安装策略
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching",
                     "SearchOrderConfig", 0)
    return (ok1 or ok2), "Windows Update 自动更新 NVIDIA 驱动已禁止"


def enable_driver_updates() -> tuple:
    """允许 Windows Update 更新 NVIDIA 驱动"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate",
            "ExcludeWUDriversInQualityUpdate", 0)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching",
            "SearchOrderConfig", 1)
    return True, "Windows Update 驱动更新已恢复"


# ==================== nvidia-smi 高级控制 ====================

def get_clocks_info() -> tuple:
    """获取 GPU 时钟频率信息"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(
        f'"{smi}" --query-gpu=clocks.gr,clocks.mem,clocks.max.gr,clocks.max.mem,'
        f'clocks.default.gr,clocks.default.mem --format=csv,noheader,nounits')
    if not ok or not out:
        return False, "无法获取时钟信息"
    parts = [p.strip() for p in out.split(",")]
    info = (f"当前: 核心 {parts[0]}MHz / 显存 {parts[1]}MHz\n"
            f"最大: 核心 {parts[2]}MHz / 显存 {parts[3]}MHz\n"
            f"默认: 核心 {parts[4]}MHz / 显存 {parts[5]}MHz")
    return True, info


def get_thermal_info() -> tuple:
    """获取 GPU 温度与风扇信息"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(
        f'"{smi}" --query-gpu=temperature.gpu,temperature.gpu.max,'
        f'fan.speed,power.draw,power.limit '
        f'--format=csv,noheader,nounits')
    if not ok or not out:
        return False, "无法获取温度信息"
    parts = [p.strip() for p in out.split(",")]
    info = (f"当前温度: {parts[0]}°C\n"
            f"最高温度: {parts[1]}°C\n"
            f"风扇转速: {parts[2]}%\n"
            f"当前功耗: {parts[3]}W\n"
            f"功耗上限: {parts[4]}W")
    return True, info


def set_power_limit() -> tuple:
    """将 GPU 功耗上限设为最大（解锁功耗墙）"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    # 先查询最大允许功耗
    ok, out = run_cmd(f'"{smi}" --query-gpu=power.max_limit --format=csv,noheader,nounits')
    if not ok or not out:
        return False, "无法查询最大功耗限制"
    max_pl = out.strip().split(",")[0].strip()
    try:
        max_pl_int = int(float(max_pl))
    except ValueError:
        return False, f"无法解析功耗值: {max_pl}"
    ok2, out2 = run_cmd(f'"{smi}" -pl {max_pl_int}')
    if ok2:
        return True, f"GPU 功耗上限已设为 {max_pl_int}W（最大值）"
    return False, f"设置功耗上限失败（需要管理员权限）: {out2[:100]}"


def set_lock_clocks() -> tuple:
    """锁定 GPU 核心频率到最大值（减少频率波动）"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    # 查询支持的最大/最小频率
    ok, out = run_cmd(f'"{smi}" --query-gpu=clocks.supported.gr.max,clocks.supported.gr.min --format=csv,noheader,nounits')
    if not ok or not out:
        # 退而求其次：使用 --lock-gpu-clocks
        ok2, out2 = run_cmd(f'"{smi}" -lgc 0,0')
        return ok2, f"尝试锁定核心频率: {out2[:100]}" if ok2 else "锁定频率失败"
    parts = [p.strip() for p in out.split(",")]
    max_clk = parts[0]
    min_clk = parts[1]
    ok2, out2 = run_cmd(f'"{smi}" -lgc {min_clk},{max_clk}')
    if ok2:
        return True, f"GPU 核心频率已锁定: {min_clk}~{max_clk} MHz"
    return False, f"锁定核心频率失败: {out2[:100]}"


def reset_lock_clocks() -> tuple:
    """解除 GPU 频率锁定"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(f'"{smi}" -rgc')
    return ok, "GPU 频率锁定已解除" if ok else f"解除锁定失败: {out[:100]}"


def reset_gpu() -> tuple:
    """重置 GPU（仅空闲状态有效）"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(f'"{smi}" -r')
    return ok, "GPU 已重置" if ok else f"GPU 重置失败（需要 GPU 空闲）: {out[:100]}"


def set_compute_mode_exclusive() -> tuple:
    """设置 GPU 计算模式为独占（减少上下文切换开销）"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(f'"{smi}" -c EXCLUSIVE_PROCESS')
    return ok, "计算模式已设为独占进程" if ok else f"设置失败: {out[:100]}"


def set_compute_mode_default() -> tuple:
    """恢复 GPU 计算模式为默认"""
    smi = _get_smi()
    if not smi:
        return False, "未找到 nvidia-smi"
    ok, out = run_cmd(f'"{smi}" -c DEFAULT')
    return ok, "计算模式已恢复为默认" if ok else f"设置失败: {out[:100]}"


# ==================== 注册表深度优化 ====================

def set_display_color_full() -> tuple:
    """设置 NVIDIA 输出色彩范围为完全 RGB（0-255）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\NVIDIA Corporation\Global\NVTweak",
                     "RmColorRange", 0)
    # 对每个 GPU 设备设置
    for full in _enum_gpu_keys():
        reg_set(winreg.HKEY_LOCAL_MACHINE, full, "RMDynamicSLMAllowed", 1)
    return ok1, "NVIDIA 色彩范围已设为完全 RGB（重启后生效）"


def set_display_color_limited() -> tuple:
    """设置 NVIDIA 输出色彩范围为有限 RGB（16-235）"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\NVIDIA Corporation\Global\NVTweak",
                    "RmColorRange", 1)
    return ok, "NVIDIA 色彩范围已设为有限 RGB（重启后生效）"


def disable_hdmi_audio() -> tuple:
    """禁用 NVIDIA HDMI 音频输出（如不需要通过 GPU 输出音频）"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Services\nvhdci",
                    "Start", 4, winreg.REG_DWORD)
    if ok:
        return True, "NVIDIA HDMI 音频已禁用（重启后生效）"
    return False, "设置失败（可能不存在此设备）"


def enable_hdmi_audio() -> tuple:
    """启用 NVIDIA HDMI 音频输出"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Services\nvhdci",
                    "Start", 3, winreg.REG_DWORD)
    return ok, "NVIDIA HDMI 音频已启用（重启后生效）" if ok else "设置失败"


def disable_nv_d3() -> tuple:
    """禁用 NVIDIA GPU D3 省电状态（减少 GPU 唤醒延迟）"""
    applied = 0
    for full in _enum_gpu_keys():
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE, full, "DisableDynamicPstate", 1)
        if ok1:
            applied += 1
    if applied:
        return True, f"已对 {applied} 个 GPU 设备禁用 D3 省电状态（重启后生效）"
    return False, "未找到可设置的 GPU 设备键"


def enable_nv_d3() -> tuple:
    """启用 NVIDIA GPU D3 省电状态（恢复默认）"""
    applied = 0
    for full in _enum_gpu_keys():
        ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE, full, "DisableDynamicPstate", 0)
        if ok1:
            applied += 1
    if applied:
        return True, f"已对 {applied} 个 GPU 设备恢复 D3 省电状态"
    return False, "未找到可设置的 GPU 设备键"


def set_shader_cache_unlimited() -> tuple:
    """设置着色器缓存大小为无限制（减少卡顿）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     NV_KEY + r"\NVTweak",
                     "RmShaderCacheSize", 0)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\NVIDIA Corporation\Global\NVTweak",
                     "RmShaderCacheSize", 0)
    return (ok1 or ok2), "着色器缓存已设为无限制（减少游戏卡顿）"


# ==================== 深度 3D 设置（Profile Inspector） ====================

INSPECTOR_ARGS = {
    "垂直同步 -> 关闭":            "-VSync=0",
    "低延迟模式 -> 开启(1帧)":     "-PrerenderLimit=1",
    "纹理过滤质量 -> 高性能":      "-TextureFilterQuality=3",
    "电源管理 -> 最高性能":        "-PowerMizerEnable=1",
    "线程优化 -> 自动":            "-ThreadedOptimization=2",
    "着色器缓存 -> 无限制":        "-ShaderCacheSize=0",
    "各向异性过滤 -> 关闭":        "-AnisotropicFiltering=0",
    "OpenGL 三重缓冲 -> 开启":     "-OGLTripleBuffer=1",
    "垂直同步 Tear Control -> 开启": "-VsyncTearingMode=1",
    "帧率限制器 -> 关闭":          "-FrameRateLimiter=0",
    "Display Cache -> 开启":       "-DisplayCache=1",
    "CUDA -> 全部 GPU":           "-CudaAll=1",
}


def inspector_available() -> bool:
    return os.path.exists(INSPECTOR)


def apply_inspector_setting(setting_arg: str) -> tuple:
    """调用 nvidiaProfileInspector.exe 静默应用设置"""
    if not inspector_available():
        return False, ("未找到 nvidiaProfileInspector.exe\n"
                       f"请下载后放入: {TOOLSDIR}\n"
                       "下载地址: https://github.com/Orbmu2k/nvidiaProfileInspector/releases")
    ok, out = run_cmd(f'"{INSPECTOR}" {setting_arg} -silent', timeout=30)
    return ok, f"已应用: {setting_arg}" if ok else f"应用失败: {out[:150]}"


def apply_all_inspector() -> tuple:
    """应用全部深度 3D 设置（12 项）"""
    if not inspector_available():
        return False, ("未找到 nvidiaProfileInspector.exe，无法应用深度 3D 设置\n"
                       f"请下载后放入: {TOOLSDIR}")
    results = []
    all_ok = True
    for name, arg in INSPECTOR_ARGS.items():
        ok, out = run_cmd(f'"{INSPECTOR}" {arg} -silent', timeout=30)
        all_ok = all_ok and ok
        results.append(f"  {'v' if ok else 'x'} {name}")
    return all_ok, "深度 3D 设置（12 项）:\n" + "\n".join(results)


# ==================== NVIDIA 控制面板 ====================

_APP_PATHS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 r"NVIDIA Corporation\NVIDIA app\CEF\NVIDIA app.exe"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 r"NVIDIA Corporation\NVIDIA app\NVIDIA app.exe"),
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                 r"NVIDIA Corporation\NVIDIA app\CEF\NVIDIA app.exe"),
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                 r"NVIDIA Corporation\NVIDIA app\NVIDIA app.exe"),
]


def _launch_nvidia_app():
    """按常见安装路径打开 NVIDIA App，返回是否成功"""
    for p in _APP_PATHS:
        if os.path.exists(p):
            ok, _ = run_cmd(f'start "" "{p}"')
            if ok:
                return True
    return False


def _find_store_control_panel_aumid():
    """新版驱动把控制面板做成商店应用（NVIDIACorp.NVIDIAControlPanel），
    从 WindowsApps 目录反推它的 AUMID；目录不可读或解析失败时用
    PowerShell Appx 模块兜底，兼容不同语言系统与 ARM 设备"""
    try:
        candidates = os.listdir(r"C:\Program Files\WindowsApps")
    except OSError:
        candidates = []
    picked = None
    for d in candidates:
        if not d.startswith("NVIDIACorp.NVIDIAControlPanel_") or \
                "__" not in d:
            continue
        head, tail = d.split("__", 1)
        # 跳过资源包一类目录（_neutral_* 结尾），优先匹配主包（_x64/_arm64）
        if head.endswith(("_x64", "_arm64")):
            return f"NVIDIACorp.NVIDIAControlPanel_{tail}" \
                   f"!NVIDIACorp.NVIDIAControlPanel"
        if picked is None:
            picked = f"NVIDIACorp.NVIDIAControlPanel_{tail}" \
                     f"!NVIDIACorp.NVIDIAControlPanel"
    if picked:
        return picked
    ok, fam = run_ps("(Get-AppxPackage 'NVIDIACorp.NVIDIAControlPanel')."
                     "PackageFamilyName", timeout=30)
    if ok and fam:
        return f"{fam.splitlines()[0].strip()}!NVIDIACorp.NVIDIAControlPanel"
    return None


def open_control_panel() -> tuple:
    """打开 NVIDIA 控制面板：老驱动 .cpl/nvcplui，新驱动商店版"""
    ok, _ = run_cmd('control nvidia.cpl', timeout=10)
    if ok:
        return True, "已打开 NVIDIA 控制面板"
    legacy = os.path.join(
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        r"NVIDIA Corporation\Control Panel Client\nvcplui.exe")
    if os.path.exists(legacy):
        ok, _ = run_cmd(f'start "" "{legacy}"')
        return (True, "已打开 NVIDIA 控制面板") if ok \
            else (False, "打开失败，请手动打开")
    aumid = _find_store_control_panel_aumid()
    if aumid:
        ok, _ = run_cmd(f'explorer.exe "shell:AppsFolder\\{aumid}"',
                        timeout=20)
        return (True, "已打开 NVIDIA 控制面板（商店版）") if ok \
            else (False, "控制面板启动失败，请从桌面右键菜单打开")
    return False, "未检测到 NVIDIA 控制面板，请从桌面右键菜单打开"


def open_geforce_experience() -> tuple:
    """打开 GeForce Experience；官方已停止维护，找不到时仅提示，不代开其他程序"""
    paths = [
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"NVIDIA Corporation\NVIDIA GeForce Experience\NVIDIA GeForce Experience.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"NVIDIA Corporation\NVIDIA GeForce Experience\NVIDIA GeForce Experience.exe"),
    ]
    for p in paths:
        if os.path.exists(p):
            ok, _ = run_cmd(f'start "" "{p}"')
            return ok, "已打开 GeForce Experience"
    return False, "未安装 GeForce Experience（官方已停止维护），请点击「打开 NVIDIA App」"


def open_nvidia_app() -> tuple:
    """打开 NVIDIA App（新版应用，含 CEF 目录变体路径）"""
    if _launch_nvidia_app():
        return True, "已打开 NVIDIA App"
    return False, "未找到 NVIDIA App，可能未安装"


def apply_game_optimizations() -> tuple:
    """一键应用游戏优化（电源+D3禁用+着色器缓存+GPU调度+Persistence）"""
    results = []
    # 电源最高性能
    ok, msg = set_max_performance()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 禁用 D3 省电
    ok, msg = disable_nv_d3()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 着色器缓存无限
    ok, msg = set_shader_cache_unlimited()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 硬件加速 GPU 调度
    ok, msg = set_gpu_scheduling()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # Persistence Mode
    ok, msg = set_persistence_mode()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 禁用遥测
    ok, msg = disable_nv_telemetry()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 禁用覆盖层
    ok, msg = disable_nv_overlay()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    # 功耗上限拉满
    ok, msg = set_power_limit()
    results.append(f"  {'v' if ok else 'x'} {msg}")
    return True, "一键游戏优化（8 项）:\n" + "\n".join(results)


# ==================== 手动快照备份 ====================

def snapshot_backup() -> tuple:
    """手动快照备份：采集 NVIDIA 分类当前状态（不改动系统）"""
    from core import backup
    keys = _enum_gpu_keys()
    for full in keys:
        backup.backup_registry("nvidia", "powermizer", "GPU电源管理",
                               winreg.HKEY_LOCAL_MACHINE, full, "PowerMizerLevel")
    backup.backup_registry("nvidia", "gpu_scheduling", "GPU硬件调度",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                           "HwSchMode")
    backup.backup_service("nvidia", "nv_telemetry", "NVIDIA遥测服务", "NvTelemetryContainer")
    return True, f"NVIDIA 状态已手动备份（{len(keys) + 2} 项）"
