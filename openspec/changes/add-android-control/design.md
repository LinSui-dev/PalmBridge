## Context
家庭与校园网络，无路由器权限。
## Goals / Non-Goals
横屏提供触控板、直接点击、跟随缩放、中文输入和快捷键。暂不支持文件传输。
## Decisions
Android WebView 本地资源，原生发送局域网唤醒包，按视频实际尺寸换算坐标。
## Risks / Trade-offs
受限网络可能无法直连，显示失败并允许重试。
