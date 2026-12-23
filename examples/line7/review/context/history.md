# CASE-37 预览偶发文件不存在
旧版本中磁盘到达配额，persistImage 失败。检查是否提前调用 markAvailable，需要同时验证成功和失败两条路径。
