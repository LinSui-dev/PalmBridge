## ADDED Requirements
### Requirement: 免登记连接
手机 SHALL 默认进入首页，扫码与历史连接不依赖手机登记，按 ID 连接仍验证电脑密码。

#### Scenario: 首次打开
- **WHEN** 本机没有身份
- **THEN** 直接显示连接首页且不创建云端手机记录
