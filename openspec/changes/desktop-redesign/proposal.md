## Why

原 Tk 窗口围绕单次扫码设计，无法容纳授权列表和多中继配置。

## What Changes

使用 PySide6 重构 Windows 主界面，保留 PalmBridge 图标和托盘行为。

## Capabilities

### New Capabilities

- `desktop-redesign`: 桌面端重构

### Modified Capabilities

暂无已归档基线规格。

## Impact

windows/host.py、tray.py、network.py、打包依赖。
