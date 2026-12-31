## ADDED Requirements
### Requirement: 兼容现有设备的前端迁移
应用 SHALL 保留已配对设备，Windows 使用 Tauri 与 Vue 管理电脑、授权和中继，Python 核心通过父子进程管道提供受限操作。

#### Scenario: 用户升级
- **WHEN** 使用已有数据启动
- **THEN** 无需重新登记手机，原有控制与撤销功能保持可用
