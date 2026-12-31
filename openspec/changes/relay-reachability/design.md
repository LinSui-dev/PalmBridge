## Context
沿用 Vue 与本地核心。
## Decisions
按中继实际转发响应标记可达性，取消耗时排序，分框显示服务。不改变已保存的配对和中继额度。
## Risks / Trade-offs
真实 TURN、额度和断网需要分别验收。
