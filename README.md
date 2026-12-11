<div align="center">

# ⚡ UKK Optimize (UKK 优化)

**Windows 系统优化工具箱 —— 19 个功能页面，纯 Python / tkinter，深色科技风 GUI**

**Open-source Windows system optimizer with 19 feature pages: junk cleaner, startup & service manager, privacy protection, file shredder, data recovery and more.**

[![License: MIT](https://img.shields.io/badge/License-MIT-8B5CF6?style=flat&logo=opensourceinitiative&logoColor=white)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows-F43F5E?style=flat&logo=windows&logoColor=white)]()
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat&logo=python&logoColor=white)]()
[![GUI](https://img.shields.io/badge/GUI-tkinter-FFC107)]()
[![Author](https://img.shields.io/badge/Author-MUOUKK-10B981?style=flat&logo=github&logoColor=white)](https://github.com/MUOUKK)

</div>

## 🔍 What is UKK Optimize?

UKK Optimize is an **open-source Windows system optimization toolbox** built with pure Python (tkinter, dark tech-style GUI, no web stack). It bundles 19 practical maintenance pages — real-time dashboard, one-click optimization, junk cleaning, startup / service / process / context-menu management, network & NVIDIA tuning, privacy protection, backup & restore, big-file finder, file shredder, data recovery, UWP app uninstaller and more.

**Keywords**: windows optimizer, system optimizer, junk cleaner, disk cleaner, startup manager, service manager, process manager, privacy protection, file shredder, secure erase, data recovery, recycle bin recovery, big file finder, UWP uninstaller, context menu editor, NVIDIA settings, DoH, DNS over HTTPS, tkinter GUI, dark theme, 系统优化, 垃圾清理, 启动项管理, 服务管理, 隐私保护, 文件粉碎, 数据恢复, 大文件管理, 右键菜单管理, 应用卸载

## 📄 19 个功能页面

| # | 页面 | 功能 |
|---|---|---|
| 1 | **仪表盘** | 实时监控：CPU/GPU 利用率折线，温度/内存/固态百分比条形图，磁盘与运行状态 |
| 2 | **一键优化** | 常见优化项聚合执行 |
| 3 | **垃圾清理** | 全盘垃圾扫描与清理 |
| 4 | **性能优化** | 系统性能相关设置 |
| 5 | **启动项管理** | 禁用前自动备份；单项与全部启用/禁用 |
| 6 | **服务管理** | 系统服务查看与控制 |
| 7 | **网络优化** | 网络调优 + DoH + Winsock/TCP-IP/防火墙/代理分项重置 + 路由追踪诊断 |
| 8 | **NVIDIA** | 17 卡：监控 / 快捷方式 / 3D 设置 / 驱动调度 / 组件服务 / 遥测清理 |
| 9 | **隐私保护** | 26 项隐私开关（活动历史 / 位置 / 云同步等，含恢复） |
| 10 | **备份与恢复** | 系统设置备份与还原 |
| 11 | **键盘测试** | WH_KEYBOARD_LL 底层钩子按键测试 |
| 12 | **系统信息** | 分组信息卡（含物理硬盘型号），后台采集 |
| 13 | **大文件管理** | 大文件扫描、逐项删除 |
| 14 | **进程管理** | 进程查看与结束 |
| 15 | **文件粉碎** | 多轮覆写，难以恢复 |
| 16 | **数据恢复** | 回收站 / 误删文件恢复（双引擎） |
| 17 | **右键菜单** | 右键菜单项禁用 / 启用 |
| 18 | **应用卸载** | UWP / 商店应用卸载（友好名显示） |
| 19 | **设置** | 自启 / 悬浮窗 / 清理 / 关于 |

## 📖 项目历史（关于 src/core 的由来）

> 本工具原始版的 `main.py`（约 4700 行单文件 GUI）曾在一次系统重置中丢失，仅存已发布的 exe。作者随后**从自己发布的 exe 反编译恢复了核心功能层**（`src/core/`，18 模块、316 个公开函数，已通过字节码等价性验证），并基于这层接口**完整重写了 GUI**（`src/ui/`，19 个页面，纯 tkinter 深色科技风）。
>
> 因此本仓库的代码分两层：`src/core/` 是经恢复验证的功能权威来源；`src/ui/` 与 `src/main.py` 是重写后的现代界面。`ui-design/index.html` 是界面原型的 HTML 设计稿。

## 🚀 快速开始

### 环境要求

- Windows 10 / 11
- Python 3.10+

### 安装运行

```bash
git clone https://github.com/MUOUKK/ukk-optimize.git
cd ukk-optimize
pip install Pillow
python src/main.py
```

> [!NOTE]
> 程序需要管理员权限执行部分系统级操作（服务管理、启动项、粉碎等），按需以管理员身份运行。
> 若启动时提示缺少模块，按提示 `pip install <模块名>` 补装即可。

## 📁 目录结构

```
src/main.py           入口：DPI 感知声明、页面路由
src/ui/               19 个功能页面（tkinter，深色科技风）
src/core/             功能核心：18 模块（清理 / 网络 / NVIDIA / 隐私 / 粉碎 / 恢复…）
src/assets/           图标资源
ui-design/            界面原型设计稿（HTML）
```

## ⚠️ 免责声明

> [!WARNING]
> 本工具涉及系统级修改（服务、启动项、注册表、文件粉碎等）。**文件粉碎后无法通过常规手段恢复，请谨慎操作并提前备份重要数据**。数据恢复功能无法保证 100% 找回。使用风险自负，请遵守相关法律法规，仅用于你自己的设备。

## 📄 License

[MIT](LICENSE)
