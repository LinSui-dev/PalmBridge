## Why
缩短连接等待，适配实机反馈。
## What Changes
并行建立信令和收集地址，优先尝试快速连接，失败时自动保留完整 ICE 和已配置的中继。
## Capabilities
### New Capabilities
- `fast-connect` 缩短连接等待
### Modified Capabilities
无已归档变更。
## Impact
手机端和桌面会话。
