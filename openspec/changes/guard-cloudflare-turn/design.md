## Context
个人使用不得超出免费额度。
## Goals / Non-Goals
本地预算耗尽、统计失效或无法核对云端时停止中继发送并保留直连功能。不代替服务商账单。
## Decisions
Windows 端通过 DPAPI 存储凭据，申请临时 TURN 凭据，按传输包预扣并定期核对云端。云端 TURN 计量有延迟，不包含 SFU 和其他服务。
## Risks / Trade-offs
核对异常时降低可连接性，优先限制费用风险。
