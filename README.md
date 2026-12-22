# 工业设备智能售后 Agent

一个可在本地运行的工业相机售后助手。客户只说“相机黑屏了”时，先核对编号和固件，再查对应的技术资料。能查询保修、起草报修单，也能在证据不够时停下来追问。

[架构与实现](docs/工业设备智能售后Agent项目详解.md) · [检索评测](docs/检索实验.md) · [项目技术追问 21 题](docs/项目技术追问.md) · [Agent 通用面试 24 题](docs/Agent通用面试.md)

> **使用边界**　独立练习项目，所有设备、手册、保修和工单均为模拟数据。默认完全离线。服务只供本机使用，未实现生产鉴权，不接入真实设备，不提供现场维修指令。

## 从一条错答开始

```text
用户    CAM-1001 有脉冲但没有图像
检索    G2-01 黑屏与无图      3.25378
        G2-04 外部触发无响应  2.21916
初次联调  模型选择 G2-01，合法但过于笼统
现在    请确认采集方式，回复「外部触发」或「普通预览」
用户    外部触发
助手    依据 G2-04 核对触发输入次数、已接收触发数和忙状态计数
```

固件约束可以防止跨版本引用，仍然可能选错主题。这次真实工具调用被整理为[离线回归用例](tests/test_clarify.py)，修改后的分支可以用同样的输入复现。

## 本机运行

### Windows PowerShell 快速启动

进入含 `demo.py` 的仓库根目录。已有 `.venv` 时，直接指定它的 Python 即可。命令行示例全程离线，无需密钥。新克隆的仓库请先看下方的“首次安装或修复依赖”。

```powershell
.\.venv\Scripts\python.exe -X utf8 demo.py
```

最后两行应返回同一个工单号，第二次 `replayed` 为 `True`。

**遇到 `ModuleNotFoundError: No module named 'langgraph'` 时**，先看运行脚本的是哪个解释器。进入项目目录不会自动切换 Python。`py` 可能仍指向系统环境，`-X utf8` 仅控制编码。

```powershell
py -X utf8 -c "import sys; print(sys.executable)"
.\.venv\Scripts\python.exe -X utf8 -c "import sys; print(sys.executable); from langgraph.graph import StateGraph; print('LangGraph OK')"
```

若第二行成功，项目环境已可用。想继续使用 `py -X utf8 demo.py`，可以在每个新窗口先激活环境，确认路径以 `.venv\Scripts\python.exe` 结尾。

```powershell
.\.venv\Scripts\Activate.ps1
py -X utf8 -c "import sys; print(sys.executable)"
py -X utf8 demo.py
```

用 `deactivate` 退出。若脚本执行策略阻止激活，或激活后 `py` 仍指向其他位置，使用快速启动的完整路径。

### 首次安装或修复依赖

本项目用 Python 3.12 验证。先运行 `py -0p` 查看本机的 Python。仅在没有虚拟环境时执行下面的创建命令。若列表显示带发行方的 `-V:供应商/版本` 标签，请用列表中的完整标签替换 `-3.12`。如果 `python --version` 已是 3.12.x，也可用 `python -m venv .venv`。

```powershell
py -3.12 -m venv .venv
```

已有环境但导入失败时从这里开始。先运行 `.\.venv\Scripts\python.exe -m pip --version`。若提示 `No module named pip`，用 `.\.venv\Scripts\python.exe -m ensurepip --upgrade` 补齐 pip。首次下载依赖通常需要网络。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X utf8 demo.py
```

### 启动本机网页

```powershell
$env:AFTERCARE_MODE = 'offline'
.\.venv\Scripts\python.exe -m uvicorn aftercare.api:app --host 127.0.0.1 --port 8000
```

在浏览器打开 [本机工作台](http://127.0.0.1:8000/) 或 [接口文档](http://127.0.0.1:8000/docs)，按 Ctrl+C 停止服务。macOS 和 Linux 将上面的解释器路径替换为 `.venv/bin/python`。

| 试试这段输入 | 推荐观察 |
|---|---|
| 先发“相机昨天还好，今天黑屏了”，再发“CAM-1001” | 识别编号，引用 VISION-G1 2.0 的 G2-01 |
| 接着发“还在保修期吗”，再发“申请报修” | 保修查询没有覆盖原始故障，确认前只出现草稿 |
| 单击确认按钮 | 生成模拟工单。若继续聊天，旧草稿将在该轮成功保存时失效 |
| 新会话发“CAM-1002 黑屏”或“CAM-2001 黑屏” | G1-01 和 U1-01 的操作路径不同 |
| 输入“CAM-3001 黑屏” | 设备有效，资料缺失，不借用旧版手册 |
| 输入“CAM-1001 有脉冲但没有图像”，再回复“普通预览” | 先核对采集方式，再按用户选择查原文 |

## 两种运行方式

- **offline**　默认。关键词分流，技术问题选得分最高的段落。可重复测试设备切换、澄清、引用和写入约束，不调用语言模型。
- **deepseek**　显式开启。模型从白名单里选择动作，拿到手册候选后只能选择证据编号或放弃。程序按编号返回手册原文。模型接口失败时返回 503，保留已有会话。每条消息最多两次推理请求，可能计费。

在线模式使用环境变量 `DEEPSEEK_API_KEY`。通过本机受信任的配置方式提供密钥，不要写进源码、截图、命令历史或提交文件。只用合成问题，问题及候选手册可能发送给模型服务。重启服务使模式变更生效。

```powershell
$env:AFTERCARE_MODE = "deepseek"
$env:AFTERCARE_MODEL = "deepseek-flash"
.\.venv\Scripts\python.exe -m uvicorn aftercare.api:app --host 127.0.0.1 --port 8000
```

设 `$env:AFTERCARE_MODE = "offline"` 后重启即可返回离线模式。`AFTERCARE_DB` 可指定数据库路径，默认在工作目录创建 `aftercare.db`。网页新会话会清除当前页面持有的 ID，不删除历史数据。

## 接口与工具

| 请求 | 字段 | 返回 |
|---|---|---|
| `POST /chat` | 首轮仅需 `message`，后续附上一个响应的 `session_id` | `answer`、`asset`、`evidence`、`trace`、`draft`、会话及模式 |
| `POST /confirm` | `session_id`、`draft_id`，后者取自 `draft.id` | `ticket_id`、`replayed` |

也可以在第二个终端验证从第一轮到重复确认的完整过程。以下会产生一张**本地模拟工单**，请在默认离线模式运行。

```powershell
$base = "http://127.0.0.1:8000"
function Send-CameraDemoPost($path, $payload) {
    $body = [Text.Encoding]::UTF8.GetBytes(($payload | ConvertTo-Json -Compress))
    Invoke-RestMethod -Uri "$base/$path" -Method Post -ContentType "application/json; charset=utf-8" -Body $body
}
$first = Send-CameraDemoPost "chat" @{message = "CAM-1001 黑屏"}
$first.answer
$next = Send-CameraDemoPost "chat" @{message = "申请报修"; session_id = $first.session_id}
$next.draft
$approval = @{session_id = $first.session_id; draft_id = $next.draft.id}
Send-CameraDemoPost "confirm" $approval
Send-CameraDemoPost "confirm" $approval
```

可选 MCP 服务通过标准输入输出运行。把客户端的命令设为虚拟环境 Python 的绝对路径，参数设为 `["-m", "aftercare.mcp_server"]`，工作目录设为仓库根目录。只提供 `find_device`、`read_manual` 和 `check_warranty` 三个查询工具。主服务复用本地函数，启动网页不依赖 MCP 客户端。

## 测试与结果

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 evaluate.py --errors
```

仅做检索评测时，系统 Python 直接运行 `python -X utf8 evaluate.py` 即可，无第三方依赖。自动化套件不消耗 API 额度，覆盖路由、错误工具、过期与并发确认、HTTP 参数校验以及真实 MCP 子进程通信。

| 检索配置 | 可答首条命中 | 可答前三条覆盖 | 正确拒答 |
|---|---:|---:|---:|
| 关闭型号和固件限制 | 16/45 | 44/45 | 7/15 |
| 关闭同义扩展 | 18/45 | 18/45 | 14/15 |
| 现有完整检索器 | 43/45 | 45/45 | 14/15 |

样本为 [60 条自建问题](eval/cases.jsonl)，语料为 [15 段虚构手册](aftercare/manuals.json)。这些数字只反映检索器在该回归集上的表现。用户确认、证据选择和澄清逻辑另行测试。未来扩展的优先顺序是独立留出集、设备归属校验、外部工单幂等和检索方案对照。
