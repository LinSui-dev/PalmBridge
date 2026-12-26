## Why
个人远程办公需要跨网认证能力。
## What Changes
扫码建立单设备绑定，拒绝过期或重复信令。
## Capabilities
### New Capabilities
- `secure-session` 跨网认证
### Modified Capabilities
无
## Impact
使用随机配对密钥和 AES-GCM 加密 MQTT 信令，WebRTC 仅开放 host 和 STUN 候选，无中继。
