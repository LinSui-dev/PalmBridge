## Why

现有其他 TURN 配置仅支持一个地址且要求输入限额。

## What Changes

支持多个服务、手动指定或自动测速选择，允许独立配置本地流量监控。

## Capabilities

### New Capabilities

- `custom-turn-provider`: 外部 TURN 服务

### Modified Capabilities

暂无已归档基线规格。

## Impact

windows/network.py、cloudrelay.py、中继设置。
