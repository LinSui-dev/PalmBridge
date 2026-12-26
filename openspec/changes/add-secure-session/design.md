## Context
家庭与校园网络，无路由器权限。
## Goals / Non-Goals
扫码建立单设备绑定，拒绝过期或重复信令。暂不支持文件传输。
## Decisions
使用随机配对密钥和 AES-GCM 加密 MQTT 信令，WebRTC 仅开放 host 和 STUN 候选，无中继。
## Risks / Trade-offs
受限网络可能无法直连，显示失败并允许重试。
