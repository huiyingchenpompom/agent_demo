# 从零搭建本地 AI　Windows 与 Ollama

**已完成的实验**　[运行记录、复杂案例和复测命令](实测与案例.md) · [受限动作客户端](client.py)。已安装时从第 4 节开始。

[回到三个实验入口](../README.md) · [本机工具探测器](./__main__.py) · [模型适配代码](../aftercare/planner.py)

目标是让同一套 Python 业务逻辑在没有云端 API Key 的情况下调用本机语言模型。先运行现成的开放权重模型，再考虑评估、知识库和微调。训练一个通用基座模型还需要语料授权、清洗、分词、分布式训练、对齐和评测，不属于这次桌面部署。

## 1　先看清运行位置

```text
浏览器 → 127.0.0.1:8000 售后服务 → Python 负责选择允许的工具、核对参数
                                           ↓
                     127.0.0.1:11434 本机 Ollama → 本地 Qwen 权重
                                           ↓
                         建议一个工具 → Python 读取模拟证据并决定是否继续
```

API 是程序间的调用接口。本机也可以通过 HTTP 调本地模型。`offline` 完全按规则运行，`ollama` 使用回环地址上的模型，`deepseek` 是需要显式选择的外部服务。三者不会自动互相切换。模型推理和 embedding 是不同任务，本例手册检索仍然使用 BM25。

## 2　硬件与选型

按约 32 GB 系统内存、Intel Core Ultra 级 CPU、Intel Arc 集成显卡的 Windows 电脑规划。先以 CPU 能运行作为验收基线，集显可使用的共享内存和物理内存不能重复相加。能否利用集显需看实际驱动、运行时与 [硬件支持](https://docs.ollama.com/gpu)，用 `ollama ps` 实测分配情况。

| 阶段 | 选择 | 取舍 |
|---|---|---|
| 验证工具调用 | [qwen3:4b](https://ollama.com/library/qwen3:4b) | 模型文件约 2.5 GB，优先验证响应格式和峰值内存 |
| 对比质量 | [qwen3:8b](https://ollama.com/library/qwen3:8b) | 模型文件约 5.2 GB，比较选错工具、格式错误和等待时间后再切换 |

文件体积不能直接当作运行内存。上下文、KV 缓存、运行时和其他应用都会占用内存。先关闭不需要的重型应用，给 4B 预留约 8 GB 空闲内存作为实验起点，保留充足磁盘空间，首次只跑一个请求。这里是容量建议，最终以本机测量为准。

## 3　准备服务和模型

1. 从 [Ollama Windows 安装说明](https://docs.ollama.com/windows) 进入官方安装程序。启动后开新 PowerShell。如果只想用本地模型，无需填云端密钥。安装、拉取权重和安装 Python 依赖需要网络。
2. 使用默认本机监听。不要把端口改成对局域网开放。若需要更换模型存储盘，按安装说明将用户环境变量 `OLLAMA_MODELS` 指到有空间的独立目录，退出托盘程序并重新启动。模型不要放进 Git 仓库。
3. 以下命令按段执行。`ollama run` 在此用于预热和检查中文输出。

```powershell
ollama --version
ollama pull qwen3:4b
ollama list
ollama run qwen3:4b "只回复本地服务正常"
ollama ps
Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags'
```

若端口拒绝连接，先确认托盘服务是否启动。需要手工启动时在一个单独窗口运行 `ollama serve`。已经监听时不用启动第二份。`/api/tags` 返回的是本机已下载的模型列表，名称要与下面配置的标签相同。[模型列表说明](https://docs.ollama.com/api/tags)

## 4　把业务程序切到本地

在仓库根目录打开 PowerShell。虚拟环境缺失时按 [根目录环境说明](../README.md) 创建。`$py` 指向当前项目的 Python。下面的环境变量只在当前窗口及子进程中生效。

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:AFTERCARE_LOCAL_MODEL = 'qwen3:4b'
$env:AFTERCARE_MODE = 'ollama'
& $py -X utf8 -m local_ai
```

`local_ai` 先读模型列表，再向 `/api/chat` 发一个两选一请求。问题是“只查设备保修日期”。验收要求返回唯一的 `action` 值 `lookup_warranty`。本地使用 [Ollama 结构化输出](https://docs.ollama.com/capabilities/structured-outputs) 约束动作，工具由 Python 执行。原生 [工具调用](https://docs.ollama.com/capabilities/tool-calling) 采用另一种回包格式。

探测通过后，以下三个命令分别验证诊断、研发助手和网页。前两个 CLI 默认离线，需显式指定 `--mode ollama`。最后一个在当前终端驻留，按 Ctrl+C 退出。

```powershell
& $py -X utf8 -m aftercare.diagnosis --mode ollama "CAM-1001 14点 黑屏"
& $py -X utf8 -m dev_assistant late --mode ollama
& $py -X utf8 -m uvicorn aftercare.api:app --host 127.0.0.1 --port 8000
```

打开 [本机网页](http://127.0.0.1:8000/)，确认左上角显示 ollama。模型只接收合成问题和必要的观察结果。服务端固定连接 127.0.0.1，关闭代理继承与重定向，只允许 `qwen3:4b` 或 `qwen3:8b`。不添加 DeepSeek 的认证头。若要验收离线能力，在下载完成后断开外网，再跑探测和诊断。

## 5　从能跑到可用

| 现象 | 先查什么 |
|---|---|
| 找不到 ollama | 安装后新开终端并用 `Get-Command ollama` 检查 |
| 10061 连接被拒 | 检查托盘、服务进程和 11434。不要先重装 Python |
| 标签不存在 | 对照 `ollama list` 和 `AFTERCARE_LOCAL_MODEL`，本项目限制两个本地标签 |
| 普通对话成功但诊断 503 | 核对服务端模型标签、是否正常生成结束、是否返回仅含 action 的 JSON，以及动作是否在本轮菜单中。先跑探测，再看多步样本 |
| 第一轮慢、进程内存高 | 先预热 4B，关掉闲置模型，缩短输入。用 `ollama ps` 检查。同步请求设置了超时，模型可能来不及返回 |
| 按钮仍然显示 offline | 重新启动当前窗口中的 uvicorn。修改变量不会改变已运行进程的配置 |

比较两种模型时固定相同输入和工具列表，分别记录冷启动、预热后耗时、合法动作比例、证据正确率、冲突时停止率以及内存峰值。不要把不同顺序但证据同样充分的路径判错。`evaluate_diagnosis.py` 只测规则路径，不能当作本机模型准确率。可用 `Measure-Command { & $py -X utf8 -m local_ai }` 做包括 Python 启动的粗略计时。模型升级后重新跑探测。

切换到 8B 前执行 `ollama stop qwen3:4b`，再拉取新标签并变更 `AFTERCARE_LOCAL_MODEL`。退回规则模式只需把 `AFTERCARE_MODE` 改为 `offline` 并重启网页后端。释放模型内存可用 `ollama stop qwen3:4b`，它不删除权重。

## 6　下一阶段

先积累无图、外触发、超时和无证据的独立题集。若问题出在召回，再为文档和查询添加本地 embedding，保留版本过滤和关键词路线。若问题出在工具选择，先精简工具描述和候选数量，分开记录“选错名称”和“参数无效”。有足够授权数据、固定评测集且轻量方法无效时，再比较微调方案。

仓库包含接入代码、接口模拟测试、实测摘要及复跑工具，不携带模型权重。速度和动作选择可能随系统负载、模型版本变化。
