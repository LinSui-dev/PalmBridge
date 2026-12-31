## Context
延续现有协议与配对数据。
## Decisions
Windows 使用 Tauri 与 Vue 管理电脑、授权和中继，Python 核心通过父子进程管道提供受限操作。低频设置按需展开，凭据不写日志。
## Risks / Trade-offs
新构建需要前端工具链，旧版可从正式发布页恢复。
