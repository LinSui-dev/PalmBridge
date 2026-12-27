## Why

现有 add-secure-session 变更描述单设备绑定，Windows 只有一份配对令牌。

## What Changes

改为多对多独立授权，保留扫码及登录后独占控制。

## Capabilities

### New Capabilities

- `multi-device-auth`: 多设备授权

### Modified Capabilities

暂无已归档基线规格。

## Impact

windows/session.py、Windows 凭据库和安卓连接逻辑。
