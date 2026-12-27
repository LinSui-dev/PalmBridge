## Context
重试和首次连接共用首页。
## Goals / Non-Goals
保持缩放，不修改协议。
## Decisions
内存画布暂存视口，模态提示拦截输入，首帧和通道均就绪后恢复。
## Risks / Trade-offs
没有可用帧时仅显示等待状态。
