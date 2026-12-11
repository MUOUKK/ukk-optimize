# -*- coding: utf-8 -*-
"""网络优化：TCP/IP 参数、DNS 配置、网卡优化、QoS、IPv6、网络重置、诊断等"""
import winreg
from core.utils import run_cmd, run_ps, log, reg_get, reg_set
from core import backup
from core import compat

# 公共 DNS 预设
DNS_PRESETS = {
    "阿里 DNS":      ("223.5.5.5", "223.6.6.6"),
    "腾讯 DNS":      ("119.29.29.29", "119.28.28.28"),
    "114 DNS":       ("114.114.114.114", "114.114.115.115"),
    "谷歌 DNS":      ("8.8.8.8", "8.8.4.4"),
    "Cloudflare DNS": ("1.1.1.1", "1.0.0.1"),
    "AdGuard DNS":   ("94.140.14.14", "94.140.15.15"),
    "百度 DNS":      ("180.76.76.76", "180.76.76.76"),
}

# ==================== TCP/IP 参数优化 ====================

def optimize_tcp() -> tuple:
    """TCP/IP 常规性能优化（一键）"""
    results = []
    cmds = [
        ("自动调节级别(normal)", "netsh int tcp set global autotuninglevel=normal"),
        ("RSS 接收方缩放(启用)", "netsh int tcp set global rss=enabled"),
        ("拥塞控制(CTCP)", "netsh int tcp set supplemental template=custom congestionprovider=ctcp"),
        ("ECN(默认)", "netsh int tcp set global ecncapability=default"),
    ]
    for name, cmd in cmds:
        ok, _ = run_cmd(cmd)
        results.append(f"  {'✓' if ok else '×'} {name}")
    # 每网卡 TCPNoDelay / TcpAckFrequency（降低延迟）
    ok2, msg2 = _set_interface_tcp_params()
    results.append(msg2)
    return True, "TCP/IP 优化完成:\n" + "\n".join(results)


def optimize_tcp_advanced() -> tuple:
    """TCP/IP 高级参数优化（注册表层面）"""
    results = []
    tcp_params = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
    settings = [
        ("Tcp1323Opts", 1, "TCP 时间戳(启用)"),
        ("SackOpts", 1, "选择性确认 SACK(启用)"),
        ("DefaultTTL", 64, "默认 TTL(64)"),
        ("TcpMaxDataRetransmissions", 5, "最大重传次数(5)"),
        ("MaxUserPort", 65534, "最大用户端口数(65534)"),
        ("TcpTimedWaitDelay", 30, "TIME_WAIT 延迟(30s)"),
        ("KeepAliveTime", 300000, "Keepalive 超时(300s)"),
        ("KeepAliveInterval", 1000, "Keepalive 间隔(1s)"),
        ("MaxConnectionsPerServer", 0, "每服务器最大连接(无限制)"),
        ("DefaultSendWindow", 65535, "默认发送窗口(65535)"),
        ("DefaultReceiveWindow", 65535, "默认接收窗口(65535)"),
    ]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, tcp_params, 0, winreg.KEY_SET_VALUE) as k:
            for name, val, desc in settings:
                try:
                    winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)
                    results.append(f"  ✓ {desc}")
                except OSError as e:
                    results.append(f"  × {desc}: {e}")
    except OSError as e:
        return False, f"无法打开注册表: {e}"
    return True, "TCP/IP 高级参数优化:\n" + "\n".join(results)


def restore_tcp_advanced() -> tuple:
    """恢复 TCP/IP 高级参数为默认值"""
    results = []
    tcp_params = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
    defaults = [
        ("Tcp1323Opts", 3, "TCP 时间戳(恢复默认)"),
        ("SackOpts", 1, "选择性确认 SACK(恢复默认)"),
        ("DefaultTTL", 128, "默认 TTL(128)"),
        ("TcpMaxDataRetransmissions", 2, "最大重传次数(恢复默认)"),
        ("MaxUserPort", 5000, "最大用户端口数(恢复默认)"),
        ("TcpTimedWaitDelay", 120, "TIME_WAIT 延迟(120s)"),
        ("KeepAliveTime", 7200000, "Keepalive 超时(恢复默认)"),
        ("KeepAliveInterval", 1000, "Keepalive 间隔(恢复默认)"),
    ]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, tcp_params, 0, winreg.KEY_SET_VALUE) as k:
            for name, val, desc in defaults:
                try:
                    winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)
                    results.append(f"  ✓ {desc}")
                except OSError:
                    results.append(f"  × {desc}")
    except OSError as e:
        return False, f"无法打开注册表: {e}"
    return True, "TCP/IP 高级参数已恢复:\n" + "\n".join(results)


def _set_interface_tcp_params() -> tuple:
    """为所有网卡接口设置 TCPNoDelay / TcpAckFrequency"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces",
                            0, winreg.KEY_READ) as k:
            i = 0
            count = 0
            while True:
                try:
                    iface = winreg.EnumKey(k, i)
                    i += 1
                    sub = rf"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{iface}"
                    winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, sub, 0, winreg.KEY_SET_VALUE)
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub, 0, winreg.KEY_SET_VALUE) as ik:
                        winreg.SetValueEx(ik, "TcpAckFrequency", 0, winreg.REG_DWORD, 1)
                        winreg.SetValueEx(ik, "TCPNoDelay", 0, winreg.REG_DWORD, 1)
                    count += 1
                except OSError:
                    break
        return True, f"  ✓ 网卡 TcpAckFrequency/TCPNoDelay 已写入（{count} 个接口）"
    except OSError as e:
        return False, f"  × 网卡参数写入失败: {e}"


# ==================== DNS 配置 ====================

def set_dns(primary: str, secondary: str) -> tuple:
    """为所有活跃物理网卡设置静态 DNS"""
    ok, out = run_ps(
        "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name")
    if not ok or not out:
        return False, "未找到活跃网卡"
    applied = []
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        ok1, _ = run_cmd(f'netsh interface ip set dns name="{name}" source=static addr={primary}')
        if secondary:
            run_cmd(f'netsh interface ip add dns name="{name}" addr={secondary} index=2')
        if ok1:
            applied.append(name)
    run_cmd("ipconfig /flushdns")
    if applied:
        return True, f"已为网卡 [{', '.join(applied)}] 设置 DNS: {primary} / {secondary}"
    return False, "DNS 设置失败"


def dns_auto() -> tuple:
    """恢复 DNS 为自动获取"""
    ok, out = run_ps(
        "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name")
    if not ok or not out:
        return False, "未找到活跃网卡"
    applied = []
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        ok1, _ = run_cmd(f'netsh interface ip set dnsservers name="{name}" source=dhcp')
        if ok1:
            applied.append(name)
    return True, f"已恢复自动获取 DNS: [{', '.join(applied)}]"


def set_doh(enable: bool) -> tuple:
    """启用/禁用 DNS over HTTPS (DoH)"""
    try:
        key_path = r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient"
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as k:
            if enable:
                winreg.SetValueEx(k, "EnableAutoDoh", 0, winreg.REG_DWORD, 2)
                msg = "已启用 DNS over HTTPS (自动模式)"
            else:
                winreg.SetValueEx(k, "EnableAutoDoh", 0, winreg.REG_DWORD, 0)
                msg = "已禁用 DNS over HTTPS"
        return True, msg
    except OSError as e:
        return False, f"DoH 设置失败: {e}"


# ==================== 网络缓存清理 ====================

def flush_all_cache() -> tuple:
    """刷新 DNS / ARP / NetBIOS 缓存"""
    results = []
    for name, cmd in [("DNS 缓存", "ipconfig /flushdns"),
                      ("ARP 缓存", "arp -d *"),
                      ("NetBIOS 缓存", "nbtstat -R")]:
        ok, _ = run_cmd(cmd)
        results.append(f"  {'✓' if ok else '×'} {name}已刷新")
    return True, "网络缓存刷新:\n" + "\n".join(results)


def flush_routing_table() -> tuple:
    """刷新路由表（非持久路由）"""
    ok, _ = run_cmd("route -f")
    return (True, "路由表已刷新（非持久路由已清除）") if ok else (False, "路由表刷新失败")


# ==================== QoS 带宽优化 ====================

def set_qos_bandwidth(reserve_zero: bool = True) -> tuple:
    """设置 QoS 可保留带宽为 0%（释放 20% 带宽限制）"""
    key_path = r"SOFTWARE\Policies\Microsoft\Windows\Psched"
    try:
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as k:
            val = 0 if reserve_zero else 20
            winreg.SetValueEx(k, "NonBestEffortLimit", 0, winreg.REG_DWORD, val)
        action = "0%（释放带宽限制）" if reserve_zero else "20%（恢复默认）"
        return True, f"QoS 可保留带宽已设为 {action}"
    except OSError as e:
        return False, f"QoS 带宽设置失败: {e}"


# ==================== IPv6 管理 ====================

def disable_ipv6() -> tuple:
    """禁用 IPv6 协议"""
    try:
        key_path = r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "DisabledComponents", 0, winreg.REG_DWORD, 0xFF)
        return True, "IPv6 已禁用（重启后生效）"
    except OSError as e:
        return False, f"IPv6 禁用失败: {e}"


def enable_ipv6() -> tuple:
    """启用 IPv6 协议"""
    try:
        key_path = r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "DisabledComponents", 0, winreg.REG_DWORD, 0x00)
        return True, "IPv6 已启用（重启后生效）"
    except OSError as e:
        return False, f"IPv6 启用失败: {e}"


# ==================== 网络重置 ====================

def reset_winsock() -> tuple:
    """重置 Winsock 目录"""
    ok, _ = run_cmd("netsh winsock reset")
    return (True, "Winsock 目录已重置（需重启生效）") if ok else (False, "Winsock 重置失败")


def reset_tcpip() -> tuple:
    """重置 TCP/IP 协议栈"""
    ok, _ = run_cmd("netsh int ip reset")
    return (True, "TCP/IP 协议栈已重置（需重启生效）") if ok else (False, "TCP/IP 重置失败")


def reset_firewall() -> tuple:
    """重置 Windows 防火墙为默认"""
    ok, _ = run_cmd("netsh advfirewall reset")
    return (True, "Windows 防火墙已重置为默认") if ok else (False, "防火墙重置失败")


def reset_network_adapters() -> tuple:
    """重置所有网络适配器（禁用后重新启用）"""
    ok, out = run_ps("Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name")
    if not ok or not out:
        return False, "未找到活跃网卡"
    count = 0
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        run_ps(f"Disable-NetAdapter -Name '{name}' -Confirm:$false")
        run_ps(f"Start-Sleep -Seconds 2; Enable-NetAdapter -Name '{name}' -Confirm:$false")
        count += 1
    return True, f"已重置 {count} 个网络适配器（禁用→重新启用）"


# ==================== 网络发现与共享 ====================

def set_network_discovery(enable: bool) -> tuple:
    """启用/禁用网络发现"""
    action = "enable" if enable else "disable"
    cmds = [
        f"netsh advfirewall firewall set rule group=\"网络发现\" new enable={action}",
        f"netsh advfirewall firewall set rule group=\"Network Discovery\" new enable={action}",
    ]
    ok_all = True
    for cmd in cmds:
        ok, _ = run_cmd(cmd)
        if not ok:
            ok_all = False
    # 启动/停止对应服务
    if enable:
        run_cmd("sc config fdPHost start= auto")
        run_cmd("sc config Netman start= auto")
        run_cmd("net start fdPHost 2>nul")
    else:
        run_cmd("sc config fdPHost start= disabled")
        run_cmd("net stop fdPHost 2>nul")
    label = "启用" if enable else "禁用"
    return (True, f"网络发现已{label}") if ok_all else (False, f"网络发现{label}部分失败")


def set_file_sharing(enable: bool) -> tuple:
    """启用/禁用文件和打印机共享"""
    action = "enable" if enable else "disable"
    cmds = [
        f"netsh advfirewall firewall set rule group=\"文件和打印机共享\" new enable={action}",
        f"netsh advfirewall firewall set rule group=\"File and Printer Sharing\" new enable={action}",
    ]
    ok_all = True
    for cmd in cmds:
        ok, _ = run_cmd(cmd)
        if not ok:
            ok_all = False
    if enable:
        run_cmd("sc config LanmanServer start= auto")
        run_cmd("net start LanmanServer 2>nul")
    else:
        run_cmd("sc config LanmanServer start= disabled")
        run_cmd("net stop LanmanServer 2>nul")
    label = "启用" if enable else "禁用"
    return (True, f"文件和打印机共享已{label}") if ok_all else (False, f"文件共享{label}部分失败")


# ==================== 代理设置 ====================

def disable_proxy() -> tuple:
    """禁用系统代理"""
    try:
        key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, "")
        # 刷新设置：rundll32 wininet.dll,InternetOptionSettings 是无效导出名
        # （实测 wininet 无此导出，调用静默无效），改调 wininet 官方刷新接口
        try:
            import ctypes
            wininet = ctypes.WinDLL("wininet")
            wininet.InternetSetOptionW(None, 39, None, 0)   # INTERNET_OPTION_SETTINGS_CHANGED
            wininet.InternetSetOptionW(None, 37, None, 0)   # INTERNET_OPTION_REFRESH
        except Exception:
            pass
        return True, "系统代理已禁用"
    except OSError as e:
        return False, f"代理设置失败: {e}"


def reset_proxy() -> tuple:
    """重置代理设置为默认（自动检测）"""
    try:
        key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            winreg.SetValueEx(k, "AutoConfigURL", 0, winreg.REG_SZ, "")
        return True, "代理设置已重置（自动检测）"
    except OSError as e:
        return False, f"代理重置失败: {e}"


# ==================== MTU 优化 ====================

def optimize_mtu() -> tuple:
    """检测并设置所有活跃网卡的 MTU 为 1500（标准以太网最大值）"""
    ok, out = run_ps(
        "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name")
    if not ok or not out:
        return False, "未找到活跃网卡"
    applied = []
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        ok1, _ = run_ps(f"Set-NetIPInterface -InterfaceAlias '{name}' -NlMtu 1500 -ErrorAction SilentlyContinue")
        if ok1:
            applied.append(name)
    if applied:
        return True, f"已优化 MTU=1500: [{', '.join(applied)}]"
    return False, "MTU 优化失败"


# ==================== LSO 管理 ====================

def set_lso(enable: bool) -> tuple:
    """禁用/启用大发送卸载 (LSOv2)"""
    ok, out = run_ps(
        "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Select-Object -ExpandProperty Name")
    if not ok or not out:
        return False, "未找到活跃网卡"
    applied = []
    val = "Enabled" if enable else "Disabled"
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        ok1, _ = run_ps(
            f"Set-NetAdapterAdvancedProperty -Name '{name}' "
            f"-RegistryKeyword '*LSOv2IPv4' -RegistryValue {'1' if enable else '0'} -ErrorAction SilentlyContinue")
        ok2, _ = run_ps(
            f"Set-NetAdapterAdvancedProperty -Name '{name}' "
            f"-RegistryKeyword '*LSOv2IPv6' -RegistryValue {'1' if enable else '0'} -ErrorAction SilentlyContinue")
        if ok1 or ok2:
            applied.append(name)
    label = "启用" if enable else "禁用"
    if applied:
        return True, f"LSOv2 已{label}: [{', '.join(applied)}]"
    return False, f"LSO {label}失败（网卡可能不支持）"


# ==================== 网络诊断 ====================

def ping_test(host: str = "8.8.8.8", count: int = 4) -> tuple:
    """Ping 测试网络连通性"""
    ok, out = run_cmd(f"ping {host} -n {count}")
    if ok:
        return True, f"Ping {host} 结果:\n{out}"
    return False, f"Ping {host} 失败:\n{out}"


def traceroute(host: str = "8.8.8.8", max_hops: int = 15) -> tuple:
    """路由追踪"""
    ok, out = run_cmd(f"tracert -d -h {max_hops} {host}", timeout=30)
    if ok:
        return True, f"路由追踪到 {host}:\n{out}"
    return False, f"路由追踪失败:\n{out}"


def network_test() -> tuple:
    """综合网络连通性测试"""
    results = []
    # 本地回环
    ok1, _ = run_cmd("ping 127.0.0.1 -n 2")
    results.append(f"  {'✓' if ok1 else '×'} 本地回环 127.0.0.1")
    # 网关
    ok_gw, gw = run_ps("(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Select-Object -First 1).NextHop")
    if ok_gw and gw.strip():
        gw_ip = gw.strip().split("\n")[0].strip()
        ok2, _ = run_cmd(f"ping {gw_ip} -n 2")
        results.append(f"  {'✓' if ok2 else '×'} 网关 {gw_ip}")
    else:
        results.append("  × 网关: 未找到默认网关")
    # 外网
    ok3, _ = run_cmd("ping 8.8.8.8 -n 2")
    results.append(f"  {'✓' if ok3 else '×'} 外网 8.8.8.8")
    # DNS 解析
    ok4, _ = run_cmd("nslookup www.baidu.com 2>nul")
    results.append(f"  {'✓' if ok4 else '×'} DNS 解析 baidu.com")
    # 统计
    passed = sum(1 for r in results if "✓" in r)
    return True, f"网络诊断（通过 {passed}/{len(results)}）:\n" + "\n".join(results)


def get_adapter_info() -> tuple:
    """获取网络适配器详细信息"""
    ok, out = run_ps(
        "Get-NetAdapter | Format-Table Name, InterfaceDescription, Status, "
        "LinkSpeed, MacAddress -AutoSize")
    if ok and out:
        return True, f"网络适配器信息:\n{out}"
    return False, "获取适配器信息失败"


# ==================== 远程差分压缩 ====================

def set_rdc(enable: bool) -> tuple:
    """禁用/启用远程差分压缩 (RDC)"""
    feature = "RDC" if enable else "RDC"
    if enable:
        ok, _ = run_cmd("DISM /Online /Enable-Feature /FeatureName:RDC /NoRestart")
        return (True, "远程差分压缩(RDC)已启用（需重启）") if ok else (False, "RDC 启用失败")
    else:
        ok, _ = run_cmd("DISM /Online /Disable-Feature /FeatureName:RDC /NoRestart")
        return (True, "远程差分压缩(RDC)已禁用（需重启）") if ok else (False, "RDC 禁用失败")


# ==================== 一键网络优化 ====================

def one_click_optimize() -> tuple:
    """一键网络优化（执行核心优化项）"""
    results = []
    # TCP 常规
    ok, msg = optimize_tcp()
    results.append(("TCP/IP 常规优化", ok, msg))
    # TCP 高级
    ok, msg = optimize_tcp_advanced()
    results.append(("TCP/IP 高级参数", ok, msg))
    # QoS
    ok, msg = set_qos_bandwidth(True)
    results.append(("QoS 带宽释放", ok, msg))
    # DNS 阿里
    ok, msg = set_dns("223.5.5.5", "223.6.6.6")
    results.append(("DNS 设置(阿里)", ok, msg))
    # 缓存清理
    ok, msg = flush_all_cache()
    results.append(("网络缓存清理", ok, msg))
    # MTU
    ok, msg = optimize_mtu()
    results.append(("MTU 优化", ok, msg))
    return True, results


# ==================== 一键网络修复（参考雷神加速器） ====================

def repair_network() -> tuple:
    """一键网络修复（参考雷神加速器网络修复功能）

    针对最常见的网络异常（打不开网页/频繁掉线/ DNS 异常/代理残留/网卡假死），
    依次执行一套安全、可逆的修复动作：
      1. 刷新 DNS/ARP/NetBIOS 缓存
      2. 重置 Winsock 目录
      3. 重置 TCP/IP 协议栈
      4. 刷新路由表
      5. 清除系统代理（恢复直连）
      6. 释放并更新 IP 地址（DHCP 续租）
      7. 重置网络适配器（禁用后重新启用，收尾、会短暂断网）
    返回 (True, 汇总文本)。需重启电脑后 Winsock/TCP-IP 重置才完全生效。
    """
    lines = []
    passed = 0
    total = 0

    def step(label, ok, detail=""):
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
        mark = "✓" if ok else "×"
        lines.append(f"  {mark} {label}" + (f" — {detail}" if detail else ""))

    # 1. 刷新网络缓存
    ok, _ = flush_all_cache()
    step("刷新 DNS / ARP / NetBIOS 缓存", ok)

    # 2. 重置 Winsock 目录
    ok, _ = reset_winsock()
    step("重置 Winsock 目录", ok)

    # 3. 重置 TCP/IP 协议栈
    ok, _ = reset_tcpip()
    step("重置 TCP/IP 协议栈", ok)

    # 4. 刷新路由表
    ok, _ = flush_routing_table()
    step("刷新路由表（清除非持久路由）", ok)

    # 5. 清除系统代理，恢复直连（reset_proxy 仅写注册表，不会弹出设置窗口）
    ok, _ = reset_proxy()
    step("清除系统代理（恢复直连）", ok)

    # 6. 释放并更新 IP 地址（DHCP 续租；release 失败多为静态 IP，可忽略）
    run_cmd("ipconfig /release >nul 2>&1")
    ok_renew, _ = run_cmd("ipconfig /renew")
    step("释放并更新 IP 地址", ok_renew)

    # 7. 重置网络适配器（禁用→重新启用，收尾，会短暂断网）
    ok, _ = reset_network_adapters()
    step("重置网络适配器（禁用→重新启用）", ok)

    summary = (f"网络修复完成（{passed}/{total} 项成功）：\n" + "\n".join(lines) +
               "\n\n提示：Winsock / TCP-IP 重置需【重启电脑】才能完全生效；"
               "若重启后仍无法上网，请再运行一次本功能。")
    return True, summary


# ==================== 手动快照备份 ====================

def snapshot_backup() -> tuple:
    """手动快照备份：采集网络优化分类当前状态（不改动系统）"""
    from core import backup
    backup_entries = [
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "Tcp1323Opts"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "DefaultTTL"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "TcpMaxDataRetransmissions"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "MaxUserPort"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "TcpTimedWaitDelay"),
    ]
    backup.backup_registry_tree("network", "tcp_advanced", "TCP/IP高级参数", backup_entries)
    return True, "网络优化状态已手动备份（TCP/IP 高级参数 5 项）"
