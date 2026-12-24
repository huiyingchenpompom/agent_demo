# 工业相机售后与研发 Agent 实验室

**第 26 课 · 为什么第 9 行写入失败，模型却没有看到？**　双击 [用我的数据.cmd](用我的数据.cmd) 选 `7`。使用一组跨时间窗的合成记录，答错可重试。详见[逐步练习与实测证据](docs/26_从第9行日志到可信评审.md)。

| 要做的事 | 在项目根目录执行 |
|---|---|
| 对照 22 个检索问题 | `.\.venv\Scripts\python.exe -X utf8 -m eval.retrieval_v2` |
| 离线重放三次诊断和 C++ 静态评审 | `.\.venv\Scripts\python.exe -X utf8 -m eval.agent_v2` |
| 同时实测本机 Qwen3 4B 和 Embedding 0.6B | `.\.venv\Scripts\python.exe -X utf8 -m eval.agent_v2 --live` |
| 运行完整回归测试 | `.\.venv\Scripts\python.exe -X utf8 -m pytest -q` |

设备诊断新增可选 `--case-id`、`--budget` 和 `--dense`。记忆只保存事件摘要及绑定信息。原文与报告单独管理。实机验收和微调对照需要相应的本机模型，常规 pytest 不会自动下载或训练模型。

**先用自己的数据跑一次**　Windows 环境准备好后双击 [用我的数据.cmd](用我的数据.cmd)，或在项目根目录执行 `.\.venv\Scripts\python.exe -X utf8 -m local_ai.workspace`。[一步一步替换代码、日志和数据](docs/换成自己的代码和日志.md) · [跨午夜的写入异常案例](examples/line7/device/runtime.txt)。

| 任务 | 练习 / 自己的输入 | 放到 `.local\我的数据` 下的文件 |
|---|---|---|
| 直接问本机 Qwen | 1 / 4 | `llm\input.txt` |
| 按设备、时间和帧查日志 | 2 / 5 | `device\query.json` + `device\runtime.txt` 或 `device\logs.csv` |
| 对比两版 C++ | 3 / 6 | `review\before` 和 `review\after`，日志和规范放进 `review\context` |

新入口只支持本机 Ollama 和离线分析。仅使用已获授权、已脱敏的资料。请勿把私人数据放进 examples。输入与报告默认留在 Git 忽略的 `.local` 中。

**C++ 提交评审**　[从 Git 到回归报告](dev_assistant/review/README.md) · [CPU 微调实验](dev_assistant/review/training/README.md)。运行 `.\.venv\Scripts\python.exe -X utf8 -m dev_assistant.review --mode ollama --dense`。仅内置示例执行 C++，外部仓库只读分析。

**黑屏实验**　[数据从哪里来，怎么查到第一个全零环节](docs/同帧黑屏实验.md)。运行 `.\.venv\Scripts\python.exe -X utf8 -m local_ai.lesson 1002-11 --mode ollama`。换成 `1002-14` 观察帧号对不上时的停止行为。

**先跟一遍执行过程**　[两个 Agent 逐步调试](docs/两个Agent逐步调试.md)。从项目根目录运行 `.\.venv\Scripts\python.exe -X utf8 -m local_ai.lesson 1001-14 --mode ollama`，再把 `1001-14` 换成 `late`。去掉 `--mode ollama` 可对照纯规则路径。另有 `-m local_ai.attention` 的小型数值实验。

**实测入口**　[Qwen3 4B 两个 Agent 的运行记录与对照实验](local_ai/实测与案例.md) · [按 SN 追查错误缺陷](dev_assistant/incident.py) · [复跑检查](local_ai/verify.py)。本地模式用受限 JSON 选择工具名，由 Python 读取合成证据。

| 方向 | 入口 | 可以验证什么 |
|---|---|---|
| 工业设备售后 | [主动诊断代码](aftercare/diagnosis/) · [源码讲解](docs/主动故障诊断.md) · [诊断面试题](docs/主动诊断与工程面试.md) | 用模拟日志改变下一步，查配置、历史故障和手册，按证据停止 |
| C++ / Qt 研发提效 | [dev_assistant](dev_assistant/README.md) | 同一组乱序请求，核对界面是否真的被旧结果覆盖 |
| 本地 AI 部署 | [local_ai](local_ai/README.md) | Windows 配置 Ollama，检查本地工具调用，切换两个原型 |

## 第一次跑主动诊断

从仓库根目录打开 PowerShell。已安装依赖时直接运行。若缺少虚拟环境，先看下文的“首次安装或修复依赖”。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m aftercare.diagnosis "CAM-1001 10点 黑屏"
& $py -X utf8 -m aftercare.diagnosis "CAM-1001 14点 黑屏"
& $py -X utf8 -m aftercare.diagnosis "CAM-1001 16点 黑屏"
& $py -X utf8 evaluate_diagnosis.py
```

网页发送“诊断 CAM-1001 14点 黑屏”可展开每步查询。默认模拟日 10 点，每次按一个整点小时调查。10 点转向触发证据，14 点转向接收超时，16 点因配置冲突停下。省略“诊断”直接发“CAM-1001 黑屏”仍可走常规手册查询。`demo.py` 保留原来的离线报修示例。

模型模式由观察记录、当前可用工具和单步决策构成受限的 ReAct 循环。Agentic RAG 允许查不同数据源及改写一次检索。默认规则回放不调用模型。模拟数据只供教学，不能由此断言真实产线的故障原因或模型准确率。

## 兼容原有售后流程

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

## 三种运行方式

- **offline**　默认。关键词分流，技术问题选得分最高的段落。可重复测试设备切换、澄清、引用和写入约束，不调用语言模型。
- **ollama**　显式开启。仅连接本机 11434 端口，需另装模型。先执行 `.\.venv\Scripts\python.exe -X utf8 -m local_ai`。详见[从零搭建](local_ai/README.md)。
- **deepseek**　显式开启。普通问答每轮至多两次模型请求。主动诊断最多五次只读操作，每次有多个可选动作时再请求模型，至多四次模型请求，问题和模拟观察结果可能发送给外部服务并计费。模型异常时返回 503，本轮不保存，绝不自动切换服务。

网页读取环境变量 `AFTERCARE_MODE`。诊断命令行默认离线，需显式传 `--mode ollama` 或 `--mode deepseek`。研发助手仅允许 offline 和 ollama。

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
| `POST /chat` | 首轮仅需 `message`，后续附上一个响应的 `session_id` | `answer`、`asset`、`evidence`、`trace`、`draft`、会话及模式。诊断另含 `diagnosis.steps`、`hour` 和 `stop` |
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
