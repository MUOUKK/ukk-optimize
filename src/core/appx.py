# -*- coding: utf-8 -*-
"""Appx 应用卸载：列出已安装的 UWP/商店应用，支持卸载。

数据来自 PowerShell `Get-AppxPackage`；卸载用 `Remove-AppxPackage`，
按 PackageFullName 精确卸载。卸载系统预装应用需管理员权限且可能失败。
"""
import json
from core.utils import run_ps


def list_appx():
    """返回应用列表 [{name, package, version}]，按名称排序。失败返回 []。

    name 采用开始菜单的友好显示名（Get-StartApps），匹配不到时回退包名；
    GUID 命名的系统组件包则从安装目录提取真实包名（如 Microsoft.Windows.FilePicker）；
    package 为 PackageFullName（用于精确卸载）。
    """
    script = (
        "$pkgs = Get-AppxPackage | "
        "Select-Object Name, PackageFullName, PackageFamilyName, Version, "
        "InstallLocation, PublisherId; "
        "$starts = Get-StartApps | Select-Object Name, AppID; "
        "$map = @{}; "
        "foreach ($s in $starts) { $pf = ($s.AppID -split '!')[0]; "
        "if ($pf) { $map[$pf] = $s.Name } }; "
        "$pkgs | ForEach-Object { "
        "  $d = $map[$_.PackageFamilyName]; "
        "  if (-not $d) { "
        "    $d = $_.Name; "
        "    if ($d -match '^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$') { "
        "      $leaf = Split-Path -Leaf $_.InstallLocation; "
        "      $suffix = '_' + $_.PublisherId; "
        "      if ($_.PublisherId -and $leaf -and $leaf.EndsWith($suffix)) { "
        "        $real = $leaf.Substring(0, $leaf.Length - 1 - $_.PublisherId.Length); "
        "        if ($real) { $d = $real } "
        "      } "
        "    } "
        "  }; "
        "  [PSCustomObject]@{ Name = $d; PackageFullName = $_.PackageFullName; "
        "Ver = $_.Version.ToString() } "
        "} | Sort-Object Name | ConvertTo-Json -Compress"
    )
    ok, out = run_ps(script, timeout=90)
    if not ok or not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    apps = []
    for a in data:
        try:
            name = a.get("Name", "?")
            package = a.get("PackageFullName", "")
            version = a.get("Ver", "")
            if package:
                apps.append({"name": name, "package": package,
                             "version": version})
        except Exception:
            continue
    return apps


def remove_appx(package):
    """卸载指定 PackageFullName 的应用，返回 (成功?, 信息)"""
    ok, out = run_ps(
        f"Remove-AppxPackage -Package '{package}' -ErrorAction Stop",
        timeout=180)
    return (True, "已卸载") if ok else (False, out or "卸载失败")