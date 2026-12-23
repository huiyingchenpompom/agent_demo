# C++ 提交评审与回归验证

一个可重复的本地实验。开发人员简化了回调校验，画面偶尔回到上一次查询的结果。如何区分“这次提交引入了问题”和“这次提交正好修复了历史问题”？

程序在临时目录建立小型 Git 仓库，真实提交两个或三个版本。业务数据、历史记录和工件编号均为合成数据。C++ 源文件、编译、测试和本地模型请求可以实际运行。旧版 [研发日志助手](../README.md) 保持原样。

## 快速运行

在仓库根目录运行。要求 Python 3.12、Git、MSVC x64 或 g++ / clang++。Windows 如果找不到 cl.exe，请打开 x64 Native Tools 命令行后启动 PowerShell。测试只用整数运算，没有 Qt 和第三方 C++ 依赖。

```powershell
# 首次安装，已有环境跳过创建
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -X utf8 -m dev_assistant.review --out .local/offline
# 本机已有这两个模型时跳过 pull
ollama pull qwen3:4b
ollama pull qwen3-embedding:0.6b
& $py -X utf8 -m dev_assistant.review --mode ollama --dense
& $py -X utf8 -m dev_assistant.review --scenario fixed --mode ollama --dense
& $py -X utf8 -m dev_assistant.review.benchmark --dense
& $py -X utf8 -m pytest tests/test_review.py -q
```

默认用固定顺序和 BM25，不发模型请求。`--mode ollama` 单独启用本机聊天模型，`--dense` 单独启用嵌入模型。推理地址固定为 `127.0.0.1:11434`。规划默认用 qwen3:4b，复用已有 AFTERCARE_LOCAL_MODEL 设置时也允许 qwen3:8b。最终结构化审查固定为 qwen3:4b。没有接入远程 API。模型不可用、超时或格式错误时检查 warnings 和 review.status。

默认报告目录为 `.local/reviews/regression` 和 `.local/reviews/fixed`。每次复跑会更新同名文件。要保留历史请用独立 `--out` 目录。打开 report.md 查看证据，graph.mmd 看实际直接调用，diff.patch 看原始变更，unit.cpp 看生成断言，result.json 看完整轨迹。样例 Git 提交在临时目录中，运行后仅保留产物。想长期保留样例 Git 历史，可在新建空目录中调用 [repository.fixture](repository.py)。

## 处理顺序

```text
旧版与新版 Git 快照 → 两份 AST → 函数差异和反向影响路径
                              ↓
             plan → observe → 还有未读工具就回到 plan
                              ↓  三项齐全
                    设计评审与测试场景
                              ↓
            内置样例编译两版 / 外部仅静态分析
                              ↓
                       报告与原始证据
```

| 阶段 | 代码 | 可核对的行为 |
|---|---|---|
| Git | [repository.py](repository.py) | 固定提交 SHA，直接读取 blob，不切分支，不拿未提交内容 |
| C++ | [analysis.py](analysis.py) | libclang 建语法树，按 USR 区分同名函数，两版边取并集，沿调用者反向广搜 |
| 日志与图 | [fixture](fixture/review_context/) | 找受影响符号的日志，按工件与代次检查冲突，比较预期的直接调用边 |
| 检索 | [knowledge.py](knowledge.py) | 标题分块，BM25 和可选向量召回，RRF 融合，标识符加分，SQLite 缓存 |
| 调度 | [flow.py](flow.py) | 三种只读工具各一次。模型选前两次的顺序，最后一种由程序执行。降级会留记录 |
| 设计评审 | [model.py](model.py) | 只接受限定结构和存在的引用。模型可提出风险、设计改进和测试场景，不能传入命令 |
| 验证 | [runner.py](runner.py) | 将场景转换成受限整数和预期布尔值。两版共用同一测试驱动，逐项比较 |
| 报告 | [report.py](report.py) | 模型风险与执行结果分开。模型说安全也不能覆盖失败的断言 |

接收条件是 `part == activePart && replyGen == activeGen`。当输入为 `42,42,7,8`，旧回复必须被拒绝。regression 删掉后半个条件，fixed 在有问题的版本上恢复双条件。架构图两次都能匹配，只有行为测试能验证这条约束是否执行。`regression` 表示至少有一项从通过变成失败，`fixed_cases` 只覆盖本次样例。编译失败或缺少编译器时显示 `unverified`。

## 接入自己的可信仓库

```powershell
# 替换为有权限分析的本地 C++ 仓库，不要在不可信仓库运行
$repo = 'D:\example\cpp-project'
& $py -X utf8 -m dev_assistant.review --repo $repo --base 'HEAD^' --head HEAD --mode ollama --dense --include include --define APP_DEMO=1
# 启动时检查最新提交，之后每 15 秒检查一次，Ctrl+C 停止
& $py -X utf8 -m dev_assistant.review.watch --repo $repo --mode ollama --dense
```

监听器前台运行，不装 Git 钩子、不改变仓库、不推送评审评论。用 `--once` 单次检查。按第一父提交跟进，单次间隔最多回看 100 次提交。发生重写或跳跃时提示并只看最新一笔。报告在 `.local/watch/<sha>`。只读取已提交的 C/C++、头文件和下列可选上下文文件。没有上下文时相应证据为空。

- `review_context/design.md`、`standard.md`、`history.md` 按 [示例格式](fixture/review_context/design.md) 编写。标题以文档内唯一标识开头。
- `review_context/calls.mmd` 使用一行一条 `caller --> callee`。支持文本形式的直接函数调用约束。图像、PDF、时序图和模块边界推理尚未接入。
- `review_context/events.jsonl` 每行一个 JSON，建议包含 id 和 symbol。通用日志按函数短名关联。只有示例的 part、activePart、replyGen、activeGen 和 painted 齐全才判断业务冲突。

仅在授权环境运行。外部仓库不执行构建、测试或模型生成的代码。静态解析也不是隔离沙箱，头文件引用可能依赖宿主机。报告含源码和日志，请保存在本机。若要接入正式 CI，应在独立、限权、无密钥的执行环境使用项目自有构建配置，限制资源并上传经清理的测试结果。

## 服务与协议实验

```powershell
# 终端 A，仅单进程，默认仅本机
& $py -m uvicorn dev_assistant.review.api:app --host 127.0.0.1 --port 8016
# 终端 B
$job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8016/reviews -ContentType 'application/json' -Body '{"scenario":"fixed","mode":"offline"}'
Invoke-RestMethod "http://127.0.0.1:8016/reviews/$($job.job)"
# MCP 用已有 CLI 报告，独立工作，不需要启动 FastAPI
.\.venv\Scripts\python.exe -X utf8 -m dev_assistant.review.mcp_client .local/reviews/regression/result.json
```

[服务](api.py) 使用单消费者和容量 4 的等待队列，超额返回 429。SQLite 保存任务状态，重启时将未完成任务标为 interrupted，不自动重放。API 只接受两个内置场景，不能传路径。[MCP 客户端](mcp_client.py) 用 stdio 启动 [Server](mcp_server.py)，只读 impact 和 test_result。服务端由宿主预先指定一份报告。没有开放 shell、任意文件读写或测试执行。接口用于本机教学，未实现多租户认证与分布式任务恢复。

## 评估边界

[检索实验](benchmark.py) 用八个片段和十个自建问题，每题一个目标。六条中文问题中两种方法均首位命中，增加四条跨语言题后，本机关键词为 6/10，混合检索为 10/10。这只能说明例子中翻译差异的影响。另见 [独立 LoRA 实验](training/README.md)。

每版最多 1000 个入选文件、单文件 2 MB、合计 24 MB、160 个翻译单元。C++17/C17 加简单 include、define，不恢复项目所有编译选项。只统计能解析到项目定义的直接调用。宏、模板、虚函数实际分派、函数指针、Qt 信号槽和未纳入构建的头文件可能遗漏。函数文本比较也会报告格式差异。模型只看截选的 diff、路径、日志和文档；报告包含截断提醒。大项目应读取 [compile_commands.json](https://clang.llvm.org/docs/JSONCompilationDatabase.html)、增量建立索引，利用运行时追踪补图并独立审核重要结论。
