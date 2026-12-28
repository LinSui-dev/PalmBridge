## Context
设备表原本同时存储手机和电脑。
## Goals / Non-Goals
免登记使用，不改电脑授权。
## Decisions
随机本机凭据只用于限流查询及短期票据。保留旧授权与直扫。
## Risks / Trade-offs
卸载丢失授权，需要重新配对。
