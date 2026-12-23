# BUG-17 · 旧请求覆盖
同一工件的两次复检请求乱序返回。旧的 replyGen 不能覆盖 activeGen 对应的当前显示。
用 part=42，activePart=42，replyGen=7，activeGen=8 复现。记录 canApply 的返回值。

# BUG-23 · 跨工件切换
工件 41 的响应到达时已经切换到 42。即便两轮代次一致，paintResult 仍应拒绝错误工件。

# NET-08 · 链路丢包
工业相机丢包要看接收队列和交换机统计。不能用传输异常解释所有表格问题。

# BUILD-01 · 构建产物
升级依赖后核对运行库、插件和发布版本。
