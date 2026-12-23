# RULE-3 · 异步回调
canApply 必须同时验证 part、activePart 和 replyGen、activeGen。取消旧任务后，已经排队的回调仍可能执行。
同工件旧代次、跨工件同代次、正常同代次都需要测试。

# RULE-8 · 证据范围
日志相关性不能证明根因。测试只能证明指定输入下的行为。
