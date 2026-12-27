## Why

Windows 仅保存一份 device.bin，手机仅有一份 localStorage.device，显示名变更和身份迁移没有分离。

## What Changes

保留稳定设备标识，电脑可改公开 ID，手机只在首次登记时填写 ID，另提供恢复码。

## Capabilities

### New Capabilities

- `device-identity`: 设备身份与恢复

### Modified Capabilities

暂无已归档基线规格。

## Impact

Windows DPAPI、Android Keystore、目录登记接口。
