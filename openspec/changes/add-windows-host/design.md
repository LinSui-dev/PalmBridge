## Context
家庭与校园网络，无路由器权限。
## Goals / Non-Goals
共享主屏并接收已认证会话的键鼠输入，允许解除绑定和阻止自动睡眠。暂不支持文件传输。
## Decisions
Python、aiortc 与 Windows API，退出时释放输入和电源请求。
## Risks / Trade-offs
受限网络可能无法直连，显示失败并允许重试。
