## ADDED Requirements
### Requirement: 竖屏配对与常驻托盘
系统 SHALL 首页和独立扫码页竖屏，认证通过后横屏，断开后恢复竖屏。
#### Scenario: 连接电脑
- **WHEN** 用户在手机端发起连接并完成认证
- **THEN** 首页和独立扫码页竖屏，认证通过后横屏，断开后恢复竖屏
### Requirement: 后备行为
系统 SHALL Windows 点叉隐藏，托盘支持恢复、断开、切换防睡眠和退出。
#### Scenario: 关闭窗口
- **WHEN** 用户点击电脑端关闭按钮
- **THEN** Windows 点叉隐藏，托盘支持恢复、断开、切换防睡眠和退出
