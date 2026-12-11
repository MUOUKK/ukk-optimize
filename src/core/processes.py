# -*- coding: utf-8 -*-
"""进程管理：列出系统进程（名称 / PID / 内存 / CPU 时间），支持强制结束进程。

数据来自 PowerShell `Get-Process`，一次取回全部进程并按内存降序排列；
结束进程为高危操作（可能影响系统稳定性），调用方需二次确认。
"""
import json
from core.utils import run_ps, log


def _to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def list_processes():
    """返回进程列表 [{pid, name, cpu_s, mem_mb}]，按内存降序。失败返回 []。"""
    script = (
        "Get-Process | Select-Object Id, ProcessName, CPU, "
        "@{N='Mem';E={[math]::Round($_.WorkingSet64/1MB,1)}} | "
        "Sort-Object Mem -Descending | ConvertTo-Json -Compress"
    )
    ok, out = run_ps(script, timeout=40)
    if not ok or not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    procs = []
    for p in data:
        try:
            pid = int(p.get("Id", 0))
            name = p.get("ProcessName", "?")
            cpu = _to_float(p.get("CPU"))
            mem = _to_float(p.get("Mem"))
            procs.append({"pid": pid, "name": name, "cpu_s": cpu, "mem_mb": mem})
        except Exception:
            continue
    return procs


def kill_process(pid):
    """强制结束指定 PID 进程，返回 (成功?, 信息)"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False, "无效的 PID"
    ok, out = run_ps(
        f"Stop-Process -Id {pid} -Force -ErrorAction Stop", timeout=30)
    return (True, "已结束进程") if ok else (False, out or "结束失败")