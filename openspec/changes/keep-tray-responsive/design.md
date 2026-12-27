## Context
Tk 更新与 asyncio 在同一线程。TrackPopupMenu 等待选择期间主循环无法继续。
## Goals / Non-Goals
保持托盘操作及会话响应，不修改协议。
## Decisions
原生回调仅记录菜单请求，Tk 定时处理，使用非模态窗口，失焦或 Escape 关闭。避免跨线程操作 Tk。
## Risks / Trade-offs
多显示器和缩放下的位置需实机确认。崩溃记录不包含完整调用栈。
