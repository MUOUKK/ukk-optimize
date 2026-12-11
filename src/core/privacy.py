# -*- coding: utf-8 -*-
"""隐私保护：遥测、广告追踪、Cortana、活动历史、位置、传感器、应用权限、网络隐私、系统隐私、使用记录"""
import os
import winreg
from core.utils import reg_set, run_cmd, run_ps, log
from core import backup
from core import compat

HOMEDIR = os.environ.get("USERPROFILE", os.path.expanduser("~"))
APPDATA = os.environ.get("APPDATA", os.path.join(HOMEDIR, "AppData", "Roaming"))
LOCALAPP = os.environ.get("LOCALAPPDATA", os.path.join(HOMEDIR, "AppData", "Local"))


# ==================== 手动快照备份 ====================

def snapshot_backup() -> tuple:
    """手动快照备份：采集隐私保护分类当前状态（不改动系统）"""
    backup.backup_registry("privacy", "telemetry_hklm", "遥测(HKLM)",
                           winreg.HKEY_LOCAL_MACHINE,
                           r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                           "AllowTelemetry")
    backup.backup_service("privacy", "telemetry_diagtrack", "遥测服务DiagTrack", "DiagTrack")
    backup.backup_service("privacy", "telemetry_dmwappush", "WAP推送服务", "dmwappushservice")
    return True, "隐私保护状态已手动备份（3 项）"


# ==================== 遥测与诊断 ====================

def disable_telemetry() -> tuple:
    """关闭 Windows 遥测数据收集"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                     "AllowTelemetry", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\DataCollection",
                     "AllowTelemetry", 0)
    # 停用诊断跟踪服务
    run_cmd("sc config DiagTrack start= disabled")
    run_cmd("net stop DiagTrack")
    run_cmd("sc config dmwappushservice start= disabled")
    run_cmd("net stop dmwappushservice")
    # 禁用遥测相关计划任务
    run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser" /DISABLE')
    run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Application Experience\ProgramDataUpdater" /DISABLE')
    run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Customer Experience Improvement Program\Consolidator" /DISABLE')
    run_cmd(r'schtasks /Change /TN "\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip" /DISABLE')
    return (ok1 or ok2), "遥测已关闭（AllowTelemetry=0，DiagTrack/dmwappushservice 已禁用，计划任务已停）"


def disable_error_reporting() -> tuple:
    """关闭 Windows 错误报告"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\Windows\Windows Error Reporting",
                     "Disabled", 1)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\Windows Error Reporting",
                     "Disabled", 1)
    run_cmd("sc config WerSvc start= disabled")
    run_cmd("net stop WerSvc")
    return (ok1 or ok2), "Windows 错误报告已关闭（WerSvc 服务已禁用）"


def disable_customer_experience() -> tuple:
    """关闭客户体验改善计划"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\SQMClient\Windows",
                     "CEIPEnable", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\AppCompat",
                     "AITEnable", 0)
    return (ok1 or ok2), "客户体验改善计划已关闭"


def disable_input_personalization() -> tuple:
    """关闭输入个性化（打字/墨迹历史收集）"""
    paths = [
        (r"Software\Microsoft\InputPersonalization", "RestrictImplicitTextCollection", 1),
        (r"Software\Microsoft\InputPersonalization", "RestrictImplicitInkCollection", 1),
        (r"Software\Microsoft\InputPersonalization\TrainedDataStore", "HarvestContacts", 0),
        (r"Software\Microsoft\Personalization\Settings", "AcceptedPrivacyPolicy", 0),
    ]
    ok = False
    for path, name, val in paths:
        r, _ = reg_set(winreg.HKEY_CURRENT_USER, path, name, val)
        ok = ok or r
    return ok, "输入个性化已关闭（不再收集打字/墨迹历史）"


# ==================== 广告与追踪 ====================

def disable_ad_id() -> tuple:
    """禁用广告追踪 ID"""
    ok, _ = reg_set(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo",
                    "Enabled", 0)
    return ok, "广告 ID 追踪已禁用" if ok else "设置失败"


def disable_tailored_experiences() -> tuple:
    """关闭个性化体验（基于诊断数据的推荐）"""
    ok1, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Privacy",
                     "TailoredExperiencesWithDiagnosticDataEnabled", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\CloudContent",
                     "DisableTailoredExperiencesWithDiagnosticData", 1)
    return (ok1 or ok2), "个性化体验已关闭（不再基于诊断数据推荐内容）"


def disable_suggested_content() -> tuple:
    """关闭建议内容和锁屏提示"""
    ok1, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "SubscribedContent-338388Enabled", 0)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "SubscribedContent-338389Enabled", 0)
    ok3, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "SubscribedContent-310093Enabled", 0)
    ok4, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "SystemPaneSuggestionsEnabled", 0)
    ok5, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "SoftLandingEnabled", 0)
    ok6, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                     "RotatingLockScreenEnabled", 0)
    return (ok1 or ok2 or ok3 or ok4 or ok5 or ok6), "建议内容/锁屏提示已关闭"


# ==================== Cortana 与搜索 ====================

def disable_cortana() -> tuple:
    """禁用 Cortana 后台"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
                     "AllowCortana", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
                     "BackgroundAppGlobalToggle", 0)
    ok3, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Search",
                     "BingSearchEnabled", 0, winreg.REG_DWORD)
    return (ok1 or ok2 or ok3), "Cortana 与后台搜索已禁用（注销后完全生效）"


def disable_web_search() -> tuple:
    """关闭开始菜单 Web 搜索"""
    ok1, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Search",
                     "BingSearchEnabled", 0, winreg.REG_DWORD)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Search",
                     "CortanaConsent", 0, winreg.REG_DWORD)
    ok3, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
                     "DisableSearchBoxSuggestions", 1)
    return (ok1 or ok2 or ok3), "开始菜单 Web 搜索已关闭（搜索仅显示本地结果）"


def disable_search_highlights() -> tuple:
    """关闭搜索高亮（搜索框中的推荐内容）"""
    ok, _ = reg_set(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\SearchSettings",
                    "IsDynamicSearchBoxEnabled", 0, winreg.REG_DWORD)
    return ok, "搜索高亮/推荐已关闭" if ok else "设置失败"


# ==================== 活动历史 ====================

def disable_activity_history() -> tuple:
    """关闭活动历史收集与上传"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\System",
                     "EnableActivityFeed", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\System",
                     "PublishUserActivities", 0)
    ok3, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\System",
                     "UploadUserActivities", 0)
    return (ok1 or ok2 or ok3), "活动历史收集与云端上传已关闭"


# ==================== 位置与传感器 ====================

def disable_location() -> tuple:
    """关闭位置追踪"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors",
                     "DisableLocation", 1)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location",
                     "Value", "Deny", winreg.REG_SZ)
    return (ok1 or ok2), "位置追踪已关闭"


def disable_sensors() -> tuple:
    """关闭传感器平台"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors",
                    "DisableSensors", 1)
    return ok, "传感器平台已关闭" if ok else "设置失败"


# ==================== 应用权限 ====================

def disable_app_access() -> tuple:
    """关闭应用对个人信息的访问（联系人/日历/邮件/通话记录）"""
    consent_keys = [
        r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\contacts",
        r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\appointments",
        r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\email",
        r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\phoneCallHistory",
        r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\userDataTaskList",
    ]
    ok = False
    for key_path in consent_keys:
        # HKCU
        r1, _ = reg_set(winreg.HKEY_CURRENT_USER, key_path, "Value", "Deny", winreg.REG_SZ)
        # HKLM
        r2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                        key_path.replace(r"Software\Microsoft", r"SOFTWARE\Microsoft"),
                        "Value", "Deny", winreg.REG_SZ)
        ok = ok or r1 or r2
    return ok, "应用对联系人/日历/邮件/通话记录的访问已拒绝"


# ==================== 网络隐私 ====================

def disable_wifi_sense() -> tuple:
    """关闭 Wi-Fi Sense（自动共享 WiFi 密码）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\PolicyManager\default\WiFi\AllowWiFiHotSpotReporting",
                     "value", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\PolicyManager\default\WiFi\AllowAutoConnectToWiFiSenseHotspots",
                     "value", 0)
    ok3, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\WcmSvc\wifinetworkmanager\features",
                     "WiFiSenseCredShared", 0)
    ok4, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\WcmSvc\wifinetworkmanager\features",
                     "WiFiSenseOpen", 0)
    return (ok1 or ok2 or ok3 or ok4), "Wi-Fi Sense 已关闭（不再自动共享/连接 WiFi）"


def disable_cross_device() -> tuple:
    """关闭跨设备体验（手机-电脑联动推送）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\System",
                     "EnableMpr", 0)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\CloudStore\SyncOnDemand",
                     "SyncOnDemand", 0)
    return (ok1 or ok2), "跨设备体验已关闭"


# ==================== 系统隐私 ====================

def disable_find_my_device() -> tuple:
    """关闭查找我的设备"""
    ok, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Policies\Microsoft\FindMyDevice",
                    "AllowFindMyDevice", 0)
    return ok, "查找我的设备已关闭" if ok else "设置失败"


def disable_push_install() -> tuple:
    """关闭推送安装（从应用商店远程推送应用到本机）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\PushToInstall",
                     "DisablePushToInstall", 1)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\PushNotifications",
                     "PushToInstallEnabled", 0)
    return (ok1 or ok2), "推送安装已关闭"


def disable_remote_assistance() -> tuple:
    """关闭远程协助"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SYSTEM\CurrentControlSet\Control\Remote Assistance",
                     "fAllowToGetHelp", 0)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SYSTEM\CurrentControlSet\Control\Remote Assistance",
                     "fAllowFullControl", 0)
    return (ok1 or ok2), "远程协助已关闭"


def disable_cloud_sync() -> tuple:
    """关闭设置云同步"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\SettingSync",
                     "DisableSettingSync", 2)
    ok2, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Policies\Microsoft\Windows\SettingSync",
                     "DisableSettingSyncUserOverride", 1)
    return (ok1 or ok2), "设置云同步已关闭"


def disable_smart_screen_online() -> tuple:
    """关闭 SmartScreen 在线检查（注意：会降低安全性）"""
    ok1, _ = reg_set(winreg.HKEY_LOCAL_MACHINE,
                     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer",
                     "SmartScreenEnabled", "Off", winreg.REG_SZ)
    ok2, _ = reg_set(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\AppHost",
                     "EnableWebContentEvaluation", 0)
    return (ok1 or ok2), "SmartScreen 在线检查已关闭（注意：可能降低安全性）"


# ==================== 使用记录清理 ====================

def clear_recent_docs() -> tuple:
    """清除最近使用文件与跳转列表记录"""
    cleaned = 0
    recent = os.path.join(APPDATA, r"Microsoft\Windows\Recent")
    if os.path.isdir(recent):
        for f in os.listdir(recent):
            try:
                p = os.path.join(recent, f)
                if os.path.isfile(p):
                    os.remove(p)
                    cleaned += 1
            except OSError:
                continue
    # 清除跳转列表
    auto_dest = os.path.join(APPDATA, r"Microsoft\Windows\Recent\AutomaticDestinations")
    if os.path.isdir(auto_dest):
        for f in os.listdir(auto_dest):
            try:
                os.remove(os.path.join(auto_dest, f))
                cleaned += 1
            except OSError:
                continue
    custom_dest = os.path.join(APPDATA, r"Microsoft\Windows\Recent\CustomDestinations")
    if os.path.isdir(custom_dest):
        for f in os.listdir(custom_dest):
            try:
                os.remove(os.path.join(custom_dest, f))
                cleaned += 1
            except OSError:
                continue
    # 关闭"最近使用"显示
    reg_set(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
            "Start_TrackDocs", 0)
    # 清空最近文档注册表记录
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\RecentDocs",
                            0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    val_name = winreg.EnumValue(k, 0)[0]
                    winreg.DeleteValue(k, val_name)
                except OSError:
                    break
    except OSError:
        pass
    return True, f"已清除 {cleaned} 条最近使用/跳转列表记录，并关闭了开始菜单跟踪"


def clear_run_history() -> tuple:
    """清除运行对话框历史"""
    cleaned = 0
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Explorer\RunMRU",
                             0, winreg.KEY_ALL_ACCESS)
        while True:
            try:
                val = winreg.EnumValue(key, 0)
                winreg.DeleteValue(key, val[0])
                cleaned += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except OSError:
        pass
    # 清除搜索框历史
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Explorer\WordWheelQuery",
                             0, winreg.KEY_ALL_ACCESS)
        while True:
            try:
                val = winreg.EnumValue(key, 0)
                winreg.DeleteValue(key, val[0])
                cleaned += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except OSError:
        pass
    # 清除资源管理器地址栏历史
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Explorer\TypedPaths",
                             0, winreg.KEY_ALL_ACCESS)
        while True:
            try:
                val = winreg.EnumValue(key, 0)
                winreg.DeleteValue(key, val[0])
                cleaned += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except OSError:
        pass
    return True, f"已清除 {cleaned} 条运行框/搜索框/地址栏历史"


def clear_clipboard_history() -> tuple:
    """清除并关闭剪贴板历史"""
    # 关闭剪贴板历史功能
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\System",
            "AllowClipboardHistory", 0)
    # 清除当前剪贴板
    run_ps("Set-Clipboard -Value $null")
    # 清除剪贴板历史文件
    clip_dir = os.path.join(LOCALAPP, "Microsoft", "Windows", "Clipboard")
    if os.path.isdir(clip_dir):
        try:
            import shutil
            for item in os.listdir(clip_dir):
                p = os.path.join(clip_dir, item)
                if os.path.isfile(p):
                    os.remove(p)
                elif os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    return True, "剪贴板历史已清除并关闭"


def clear_powershell_history() -> tuple:
    """清除 PowerShell 命令历史"""
    cleaned = 0
    ps_history = os.path.join(APPDATA, "Microsoft", "Windows", "PowerShell", "PSReadLine", "ConsoleHost_history.txt")
    if os.path.isfile(ps_history):
        try:
            os.remove(ps_history)
            cleaned += 1
        except OSError:
            pass
    # 清除 CMD 历史（注册表）
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Explorer\RunMRU",
                             0, winreg.KEY_ALL_ACCESS)
        # Already handled by clear_run_history, skip here
        winreg.CloseKey(key)
    except OSError:
        pass
    return True, f"PowerShell 命令历史已清除（{cleaned} 个文件）"


def clear_event_logs() -> tuple:
    """清除 Windows 事件查看器日志"""
    ok, _ = run_ps(
        "Get-WinEvent -ListLog * -ErrorAction SilentlyContinue | "
        "Where-Object {$_.RecordCount -gt 0 -and $_.IsEnabled} | "
        "ForEach-Object { [System.Diagnostics.Eventing.Reader.EventLogSession]::GlobalSession.ClearLog($_.LogName) }"
    )
    return ok, "Windows 事件日志已清除" if ok else "事件日志清除完成（部分日志可能需要特殊权限）"


# ==================== 恢复函数 ====================

def restore_telemetry() -> tuple:
    """恢复 Windows 遥测"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
            "AllowTelemetry", 3)
    run_cmd("sc config DiagTrack start= auto")
    run_cmd("net start DiagTrack")
    run_cmd("sc config dmwappushservice start= auto")
    return True, "遥测已恢复（AllowTelemetry=3，DiagTrack 服务已启用）"


def restore_cortana() -> tuple:
    """恢复 Cortana"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
            "AllowCortana", 1)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
            "BackgroundAppGlobalToggle", 1)
    return True, "Cortana 已恢复（注销后生效）"


def restore_web_search() -> tuple:
    """恢复开始菜单 Web 搜索"""
    reg_set(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Search",
            "BingSearchEnabled", 1, winreg.REG_DWORD)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
            "DisableSearchBoxSuggestions", 0)
    return True, "开始菜单 Web 搜索已恢复"


def restore_activity_history() -> tuple:
    """恢复活动历史"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\System",
            "EnableActivityFeed", 1)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\System",
            "PublishUserActivities", 1)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\System",
            "UploadUserActivities", 1)
    return True, "活动历史已恢复"


def restore_location() -> tuple:
    """恢复位置追踪"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors",
            "DisableLocation", 0)
    reg_set(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location",
            "Value", "Allow", winreg.REG_SZ)
    return True, "位置追踪已恢复"


def restore_cloud_sync() -> tuple:
    """恢复设置云同步"""
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\SettingSync",
            "DisableSettingSync", 0)
    reg_set(winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\Microsoft\Windows\SettingSync",
            "DisableSettingSyncUserOverride", 0)
    return True, "设置云同步已恢复"


# ==================== 项目注册表 ====================

# 分区: [(key, name, desc, fn, is_safe)]
PRIVACY_CATEGORIES = [
    ("遥测与诊断", [
        ("telemetry",        "关闭遥测",          "禁用诊断数据收集、DiagTrack 服务与计划任务", disable_telemetry, True),
        ("error_reporting",  "关闭错误报告",      "禁用 Windows Error Reporting 与 WerSvc 服务", disable_error_reporting, True),
        ("customer_exp",     "关闭客户体验计划",  "禁用 SQM 客户体验改善计划与应用兼容性遥测", disable_customer_experience, True),
        ("input_personal",   "关闭输入个性化",    "停止收集打字/墨迹历史与联系人信息", disable_input_personalization, True),
    ]),
    ("广告与追踪", [
        ("ad_id",            "关闭广告 ID",       "禁用个性化广告追踪标识符", disable_ad_id, True),
        ("tailored_exp",     "关闭个性化体验",    "不再基于诊断数据推荐内容", disable_tailored_experiences, True),
        ("suggested",        "关闭建议内容",      "关闭锁屏提示/建议/软着陆", disable_suggested_content, True),
    ]),
    ("Cortana 与搜索", [
        ("cortana",          "禁用 Cortana",      "关闭 Cortana 与后台搜索", disable_cortana, True),
        ("web_search",       "关闭 Web 搜索",     "开始菜单搜索仅显示本地结果", disable_web_search, True),
        ("search_highlight", "关闭搜索高亮",      "搜索框不再显示推荐内容", disable_search_highlights, True),
    ]),
    ("活动历史", [
        ("activity",         "关闭活动历史",      "停止收集与上传活动时间线数据", disable_activity_history, True),
    ]),
    ("位置与传感器", [
        ("location",         "关闭位置追踪",      "禁用 GPS/Wi-Fi 定位服务", disable_location, True),
        ("sensors",          "关闭传感器",        "禁用传感器平台", disable_sensors, True),
    ]),
    ("应用权限", [
        ("app_access",       "关闭应用权限",      "拒绝应用访问联系人/日历/邮件/通话记录", disable_app_access, True),
    ]),
    ("网络隐私", [
        ("wifi_sense",       "关闭 Wi-Fi Sense",  "停止自动共享/连接 WiFi 密码", disable_wifi_sense, True),
        ("cross_device",     "关闭跨设备体验",    "停止手机-电脑联动推送", disable_cross_device, True),
    ]),
    ("系统隐私", [
        ("find_device",      "关闭查找设备",      "禁用 Find My Device 定位", disable_find_my_device, True),
        ("push_install",     "关闭推送安装",      "禁止应用商店远程推送应用到本机", disable_push_install, True),
        ("remote_assist",    "关闭远程协助",      "禁用远程协助邀请", disable_remote_assistance, True),
        ("cloud_sync",       "关闭设置云同步",    "停止同步设置到微软账户", disable_cloud_sync, True),
        ("smart_screen",     "关闭 SmartScreen",  "关闭在线安全检查（注意降低安全性）", disable_smart_screen_online, False),
    ]),
    ("使用记录清理", [
        ("recent_docs",      "清除最近使用记录",  "清空最近文件/跳转列表并停止跟踪", clear_recent_docs, True),
        ("run_history",      "清除运行框/搜索历史", "清空运行框/搜索框/地址栏历史", clear_run_history, True),
        ("clipboard",        "清除剪贴板历史",    "清空并关闭剪贴板历史功能", clear_clipboard_history, True),
        ("ps_history",       "清除 PowerShell 历史", "清空 PowerShell 命令历史文件", clear_powershell_history, True),
        ("event_logs",       "清除事件日志",      "清空 Windows 事件查看器所有日志", clear_event_logs, True),
    ]),
]

# 扁平化字典（兼容旧代码）
PRIVACY_ITEMS = {}
for cat_name, items in PRIVACY_CATEGORIES:
    for key, name, desc, fn, is_safe in items:
        PRIVACY_ITEMS[key] = (name, desc, fn)

# 恢复函数映射
RESTORE_MAP = {
    "telemetry": restore_telemetry,
    "cortana": restore_cortana,
    "web_search": restore_web_search,
    "activity": restore_activity_history,
    "location": restore_location,
    "cloud_sync": restore_cloud_sync,
}


def get_safe_keys():
    """返回所有标记为安全的项 key"""
    keys = []
    for cat_name, items in PRIVACY_CATEGORIES:
        for key, name, desc, fn, is_safe in items:
            if is_safe:
                keys.append(key)
    return keys
