# FLOW-01
captureDone 经 drainQueue 到 handleFrame。调用方收到 markAvailable 通知后立即读图，不保证自动重试。
