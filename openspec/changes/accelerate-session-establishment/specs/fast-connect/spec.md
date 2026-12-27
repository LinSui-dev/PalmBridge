## ADDED Requirements
### Requirement: 缩短连接等待
系统 SHALL 并行建立信令和收集地址，优先尝试快速连接，失败时自动保留完整 ICE 和已配置的中继。
#### Scenario: 缩短连接等待
- **WHEN** 用户连接已绑定的电脑
- **THEN** 并行建立信令和收集地址，优先尝试快速连接，失败时自动保留完整 ICE 和已配置的中继
