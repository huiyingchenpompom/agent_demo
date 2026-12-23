# UI-7 · 预览结果接收约束
结果从 onReply 到 paintResult，再由 canApply 判断是否允许写屏。
part 必须等于 activePart，且 replyGen 必须等于 activeGen。
同工件再次查询时只比工件号会造成旧代次结果覆盖最新复检结果。
图中每条边表示预期直接调用。函数仍然存在不能证明内部条件正确。

# UI-9 · 线程约束
UI 操作必须回到界面线程。当前小样仅验证接收条件，未部署 Qt 事件循环。
