# -*- coding: utf-8 -*-
"""备份与恢复模块：在修改系统设置前自动备份原始值，支持一键恢复。

备份存储格式：JSON 文件，位于程序目录下 backup/kuu_backup.json
每条备份记录包含：
  - category: 分类（performance/network/privacy/nvidia/service/startup）
  - key: 操作唯一标识
  - label: 人类可读名称
  - timestamp: 备份时间
  - type: 备份类型（registry / service / cmd_output / startup_item）
  - data: 备份数据（结构因类型而异）
"""
import json
import os
import time
import winreg
from core.utils import log, run_cmd, run_ps, reg_get, app_root

BACKUP_DIR = os.path.join(app_root(), "backup")
BACKUP_FILE = os.path.join(BACKUP_DIR, "kuu_backup.json")


def _load() -> list:
    """加载备份列表"""
    if not os.path.exists(BACKUP_FILE):
        return []
    try:
        with open(BACKUP_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save(data: list):
    """保存备份列表"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    with open(BACKUP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ==================== 备份操作 ====================

def backup_registry(category, key, label, root, subkey, name):
    """备份单个注册表值。如果值不存在也会记录（恢复时删除）。"""
    data = _load()
    # 移除同 key 的旧备份
    data = [d for d in data if not (d.get("key") == key and d.get("category") == category)]
    current_val = reg_get(root, subkey, name)
    entry = {
        "category": category,
        "key": key,
        "label": label,
        "timestamp": _timestamp(),
        "type": "registry",
        "root": _root_to_str(root),
        "subkey": subkey,
        "name": name,
        "had_value": current_val is not None,
        "value": current_val,
    }
    data.append(entry)
    _save(data)
    log(f"  [备份] {label}: 注册表 {subkey}\\{name} = {current_val}")


def backup_registry_tree(category, key, label, entries):
    """批量备份多个注册表值。
    entries: [(root, subkey, name), ...]
    """
    data = _load()
    data = [d for d in data if not (d.get("key") == key and d.get("category") == category)]
    values = []
    for root, subkey, name in entries:
        val = reg_get(root, subkey, name)
        values.append({
            "root": _root_to_str(root),
            "subkey": subkey,
            "name": name,
            "had_value": val is not None,
            "value": val,
        })
    entry = {
        "category": category,
        "key": key,
        "label": label,
        "timestamp": _timestamp(),
        "type": "registry_tree",
        "values": values,
    }
    data.append(entry)
    _save(data)
    log(f"  [备份] {label}: {len(values)} 个注册表值")


def backup_service(category, key, label, service_name):
    """备份服务配置（状态 + 启动类型）"""
    data = _load()
    data = [d for d in data if not (d.get("key") == key and d.get("category") == category)]
    ok, out = run_cmd(f'sc qc "{service_name}"')
    ok2, out2 = run_cmd(f'sc query "{service_name}"')
    entry = {
        "category": category,
        "key": key,
        "label": label,
        "timestamp": _timestamp(),
        "type": "service",
        "service_name": service_name,
        "qc_output": out if ok else "",
        "query_output": out2 if ok2 else "",
    }
    # 获取当前启动类型
    start_type = None
    if ok and "AUTO_START" in out:
        start_type = "auto"
    elif ok and "DEMAND_START" in out:
        start_type = "demand"
    elif ok and "DISABLED" in out:
        start_type = "disabled"
    entry["start_type"] = start_type
    data.append(entry)
    _save(data)
    log(f"  [备份] {label}: 服务 {service_name} (启动类型: {start_type})")


def backup_cmd_output(category, key, label, cmd):
    """备份命令输出（用于无法直接通过注册表恢复的设置）"""
    data = _load()
    data = [d for d in data if not (d.get("key") == key and d.get("category") == category)]
    ok, out = run_cmd(cmd)
    entry = {
        "category": category,
        "key": key,
        "label": label,
        "timestamp": _timestamp(),
        "type": "cmd_output",
        "cmd": cmd,
        "output": out if ok else "",
    }
    data.append(entry)
    _save(data)
    log(f"  [备份] {label}: 命令输出已保存")


def backup_startup_item(category, key, label, item_data):
    """备份启动项（名称 + 命令 + 来源）"""
    data = _load()
    data = [d for d in data if not (d.get("key") == key and d.get("category") == category)]
    entry = {
        "category": category,
        "key": key,
        "label": label,
        "timestamp": _timestamp(),
        "type": "startup_item",
        "item": item_data,
    }
    data.append(entry)
    _save(data)


# ==================== 手动快照备份 ====================

def snapshot_category(category):
    """手动快照备份：采集指定分类的当前系统状态写入备份（不改动系统）"""
    if category == "performance":
        from core import performance
        return performance.snapshot_backup()
    elif category == "network":
        from core import network
        return network.snapshot_backup()
    elif category == "privacy":
        from core import privacy
        return privacy.snapshot_backup()
    elif category == "nvidia":
        from core import nvidia
        return nvidia.snapshot_backup()
    return False, f"分类 [{category}] 不支持手动快照备份"


def manual_backup_all():
    """手动立即备份：采集全部支持手动快照的分类当前状态（不改动系统）"""
    categories = ("performance", "network", "privacy", "nvidia")
    log("======== 开始手动备份 ========")
    ok_count = 0
    for cat in categories:
        ok, msg = snapshot_category(cat)
        if ok:
            ok_count += 1
        log(f"  [{'成功' if ok else '失败'}] {msg}")
    log(f"======== 手动备份结束: 成功 {ok_count} / 共 {len(categories)} 个分类 ========")
    return ok_count == len(categories), f"成功 {ok_count} / {len(categories)} 个分类"


# ==================== 恢复操作 ====================

def _str_to_root(s):
    """字符串转注册表根键"""
    mapping = {
        "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
        "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
        "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
        "HKEY_USERS": winreg.HKEY_USERS,
        "HKEY_CURRENT_CONFIG": winreg.HKEY_CURRENT_CONFIG,
    }
    return mapping.get(s, winreg.HKEY_LOCAL_MACHINE)


def _root_to_str(root):
    """注册表根键转字符串"""
    mapping = {
        winreg.HKEY_LOCAL_MACHINE: "HKEY_LOCAL_MACHINE",
        winreg.HKEY_CURRENT_USER: "HKEY_CURRENT_USER",
        winreg.HKEY_CLASSES_ROOT: "HKEY_CLASSES_ROOT",
        winreg.HKEY_USERS: "HKEY_USERS",
        winreg.HKEY_CURRENT_CONFIG: "HKEY_CURRENT_CONFIG",
    }
    return mapping.get(root, "HKEY_LOCAL_MACHINE")


def _restore_registry(entry):
    """恢复单个注册表值"""
    root = _str_to_root(entry["root"])
    subkey = entry["subkey"]
    name = entry["name"]
    if entry.get("had_value"):
        val = entry["value"]
        # 判断值类型
        if isinstance(val, int):
            vtype = winreg.REG_DWORD
        elif isinstance(val, str):
            vtype = winreg.REG_SZ
        else:
            vtype = winreg.REG_SZ
            val = str(val)
        try:
            with winreg.CreateKeyEx(root, subkey, 0,
                                    winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.SetValueEx(k, name, 0, vtype, val)
            return True, f"注册表 {subkey}\\{name} 已恢复为 {val}"
        except OSError as e:
            return False, f"恢复注册表失败: {e}"
    else:
        # 原始值不存在，删除当前值
        try:
            with winreg.OpenKey(root, subkey, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.DeleteValue(k, name)
            return True, f"注册表 {subkey}\\{name} 已删除（恢复原始状态）"
        except OSError:
            return True, f"注册表 {subkey}\\{name} 本就不存在，无需恢复"


def _restore_registry_tree(entry):
    """恢复批量注册表值"""
    results = []
    for v in entry.get("values", []):
        root = _str_to_root(v["root"])
        subkey = v["subkey"]
        name = v["name"]
        if v.get("had_value"):
            val = v["value"]
            if isinstance(val, int):
                vtype = winreg.REG_DWORD
            elif isinstance(val, str):
                vtype = winreg.REG_SZ
            else:
                vtype = winreg.REG_SZ
                val = str(val)
            try:
                with winreg.CreateKeyEx(root, subkey, 0,
                                        winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                    winreg.SetValueEx(k, name, 0, vtype, val)
                results.append((True, f"{name} = {val}"))
            except OSError as e:
                results.append((False, f"{name}: {e}"))
        else:
            try:
                with winreg.OpenKey(root, subkey, 0,
                                    winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                    winreg.DeleteValue(k, name)
                results.append((True, f"{name} 已删除"))
            except OSError:
                results.append((True, f"{name} 本不存在"))
    return all(r[0] for r in results), "; ".join(r[1] for r in results)


def _restore_service(entry):
    """恢复服务配置"""
    svc = entry.get("service_name", "")
    start_type = entry.get("start_type", "auto")
    type_map = {"auto": "auto", "demand": "demand", "disabled": "disabled"}
    sc_type = type_map.get(start_type, "auto")
    ok, out = run_cmd(f'sc config "{svc}" start= {sc_type}')
    if ok:
        # 尝试启动服务
        run_cmd(f'net start "{svc}"')
        return True, f"服务 {svc} 已恢复为 {sc_type} 启动"
    return False, f"恢复服务 {svc} 失败: {out}"


def _restore_startup_item(entry):
    """恢复启动项"""
    item = entry.get("item", {})
    name = item.get("name", "")
    command = item.get("command", "")
    source = item.get("source", "")
    if not name or not command:
        return False, "启动项数据不完整"
    # 写回注册表 Run 键
    if "HKCU" in source:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
                                    0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, command)
            return True, f"启动项 {name} 已恢复到 HKCU Run"
        except OSError as e:
            return False, f"恢复启动项失败: {e}"
    elif "HKLM" in source:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE,
                                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
                                    0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, command)
            return True, f"启动项 {name} 已恢复到 HKLM Run"
        except OSError as e:
            return False, f"恢复启动项失败: {e}"
    return False, f"不支持恢复来源: {source}"


def restore_entry(entry):
    """恢复单条备份记录"""
    etype = entry.get("type", "")
    if etype == "registry":
        return _restore_registry(entry)
    elif etype == "registry_tree":
        return _restore_registry_tree(entry)
    elif etype == "service":
        return _restore_service(entry)
    elif etype == "startup_item":
        return _restore_startup_item(entry)
    elif etype == "cmd_output":
        return True, "命令输出类备份无需恢复（仅记录用）"
    else:
        return False, f"未知备份类型: {etype}"


def restore_all():
    """一键恢复所有备份"""
    data = _load()
    if not data:
        return True, "没有需要恢复的备份"
    log(f"======== 开始恢复 {len(data)} 项备份 ========")
    success_count = 0
    fail_count = 0
    for entry in data:
        ok, msg = restore_entry(entry)
        label = entry.get("label", entry.get("key", ""))
        if ok:
            success_count += 1
            log(f"  ✅ [{label}] {msg}")
        else:
            fail_count += 1
            log(f"  ❌ [{label}] {msg}")
    log(f"======== 恢复完成: 成功 {success_count} / 失败 {fail_count} / 共 {len(data)} 项 ========")
    return fail_count == 0, f"恢复完成: 成功 {success_count} 项, 失败 {fail_count} 项"


def restore_category(category):
    """恢复指定分类的所有备份"""
    data = _load()
    entries = [d for d in data if d.get("category") == category]
    if not entries:
        return True, f"分类 [{category}] 没有备份记录"
    log(f"======== 恢复分类 [{category}] 共 {len(entries)} 项 ========")
    success_count = 0
    for entry in entries:
        ok, msg = restore_entry(entry)
        label = entry.get("label", "")
        if ok:
            success_count += 1
            log(f"  ✅ [{label}] {msg}")
        else:
            log(f"  ❌ [{label}] {msg}")
    log(f"======== 恢复完成: 成功 {success_count} / {len(entries)} 项 ========")
    return True, f"分类 [{category}] 恢复完成: 成功 {success_count} 项"


def list_backups():
    """列出所有备份记录，按分类分组"""
    data = _load()
    return data


def clear_backups():
    """清空所有备份"""
    _save([])
    return True, "已清空所有备份记录"


def get_backup_count():
    """获取备份总数"""
    return len(_load())


def get_backup_summary():
    """获取备份摘要（按分类统计）"""
    data = _load()
    summary = {}
    for d in data:
        cat = d.get("category", "other")
        if cat not in summary:
            summary[cat] = 0
        summary[cat] += 1
    return summary
