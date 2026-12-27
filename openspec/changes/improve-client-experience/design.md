## Context
1080p 核显电脑，家宽和联通手机。
## Goals / Non-Goals
首页和独立扫码页竖屏，认证通过后横屏，断开后恢复竖屏。Windows 点叉隐藏，托盘支持恢复、断开、切换防睡眠和退出。不改变设备绑定格式。
## Decisions
保持同一 Activity 和 WebView。使用原生托盘消息；注册失败时保留可见窗口。
## Risks / Trade-offs
系统差异和网络限制需要实机回归。
