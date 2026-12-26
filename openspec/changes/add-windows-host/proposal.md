## Why
个人远程办公需要电脑端能力。
## What Changes
共享主屏并接收已认证会话的键鼠输入，允许解除绑定和阻止自动睡眠。
## Capabilities
### New Capabilities
- `windows-host` 电脑端
### Modified Capabilities
无
## Impact
Python、aiortc 与 Windows API，退出时释放输入和电源请求。
