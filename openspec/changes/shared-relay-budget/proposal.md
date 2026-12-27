## Why

本地 SQLite 只能约束单台电脑，账户统计存在延迟。

## What Changes

同一 Cloudflare 账户全部电脑合用 300 GB 预算，保留现有 500 GB 云端保护。

## Capabilities

### New Capabilities

- `shared-relay-budget`: 共享中继预算

### Modified Capabilities

暂无已归档基线规格。

## Impact

windows/budget.py、cloudrelay.py、共享额度服务。
