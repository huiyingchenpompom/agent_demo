# IMG-01 发布约束
handleFrame 只有在 persistImage 返回 true 后才能调用 markAvailable。写入失败时只能 keepPending，严禁通知前端图片可用。
