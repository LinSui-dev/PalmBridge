## ADDED Requirements
### Requirement: 兼容现有设备的前端迁移
应用 SHALL 保留已配对设备，Android 保留原生权限、安全存储和低延迟触控，Vue 管理首页连接与设备列表。

#### Scenario: 用户升级
- **WHEN** 使用已有数据启动
- **THEN** 无需重新登记手机，原有控制与撤销功能保持可用
