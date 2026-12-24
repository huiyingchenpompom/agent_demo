"""A local, step-gated lab. No default answers or live model requests."""
from pathlib import Path
import json
from shutil import copytree
from tempfile import TemporaryDirectory

from aftercare.diagnosis import context, local_data
from aftercare.diagnosis.local import diagnose
from dev_assistant.review.flow import run
from local_ai.input_report import save


def teach(ask=input, show=print):
    def checkpoint(question, expected, hint, why):
        while True:
            answer = ask(question + "（输入 q 暂停） ").strip().lower()
            if answer == "q":
                show("本轮暂停。下次可以从头重练。")
                return False
            if answer in expected:
                show("答对了。" + why)
                return True
            show("再看一眼。" + hint)

    src = Path(__file__).resolve().parents[1]/"examples/line7"
    root = src/"noisy"
    show("第 1 步　报告里有，模型就一定见过吗？")
    show("打开 aftercare/diagnosis/local_data.py 的 logs。按设备、帧和时间筛掉其他设备和未来的记录。")
    q = local_data.request(root)
    rows, counts = local_data.logs(root,q)
    show(f"文件共 {counts['total']} 行，符合条件的有 {len(rows)} 行。")
    for row in rows:
        show(f"{row['id']}　{row['event']}　{row['text']}")
    show("旧版 rows[:6] 选中 " + "、".join(r["id"] for r in rows[:6]))
    if not checkpoint("哪一行能直接证明这次写入被拒绝？填原始行号。",{"9","第9行","runtime.txt:9"},
                      "FRAME_OK 只说明收到图。找 persistImage 返回 EACCES 的那一行。",
                      "第 9 行存在于查询结果，但只取前六行就把它排除了。"):
        return 1

    show("\n第 2 步　读 aftercare/diagnosis/context.py 的 choose_logs。")
    show("先按事件重要性选，再把同类重复进度放后面，最后恢复时间顺序。离线只预览候选，不调用 Qwen。")
    show("新版选中 " + "、".join(r["id"] for r in context.choose_logs(rows)))
    if not checkpoint("第 7 行 READY 证明了哪件事？ A 发过通知  B 文件已写入  C 已读回图片",{"a","发过通知"},
                      "把 READY、WRITE_OK、READ_OK 分别看成三个独立事件。",
                      "先发出通知、后出现失败是可核对的顺序，仍需确认同一次写入尝试。"):
        return 2

    with TemporaryDirectory() as temp:
        sandbox = Path(temp)
        args = dict(memory_path=sandbox/"case.sqlite",case_id="coach714")
        first = diagnose(root,**args)
        show("\n第 3 步　读 dev_assistant/review/knowledge.py 的 retrieve。")
        show("检索把最可能有用的手册片段带回程序。先看这次的错误码，再决定哪一节值得读。")
        for h in first["observations"]["search_manual"]:
            show(f"{h['id']} 排序分 {h['score']}　{h['text']}")
        if not checkpoint("历史案例是 ENOSPC，本次日志应按哪个错误码查手册？",{"eacces"},
                          "用第 9 行的原始码。手册能解释含义，不能替当前事件作证。",
                          "EACCES 表示访问被拒绝。还要核对写入路径和服务账号，不能认定具体权限变更。"):
            return 3

        show("\n第 4 步　读 aftercare/diagnosis/local.py 的 plan 和 diagnose。")
        show("实际路径 " + " → ".join(s["action"] for s in first["steps"]))
        show("补查预算为 3。每次从允许的工具中选一个，执行后从菜单移除。离线由程序选，有多个选项时可用本机模型选。")
        if not checkpoint("本次只要求直接证据，手册已命中，哪个工具可以跳过？ A 查日志 B 查历史",{"b","查历史","search_history"},
                          "先看本次只读查询的结果。没有规定每次一定要把预算用完。",
                          "本次省下查历史的一步。问历史案例或没有命中错误码时路径会变化。"):
            return 4

        show("\n第 5 步　读 aftercare/diagnosis/memory.py 的 load 和 save。")
        show("案件摘要上次只记事件码、状态和数量。现在往后查 13 秒。")
        later = copytree(root,sandbox/"later")
        def replay(second):
            query = {**q,"at":f"2026-06-08 10:00:{second}"}
            (later/"query.json").write_text(json.dumps(query),encoding="utf8")
            turn = diagnose(later,**args)
            show(f"旧状态 {turn['memory']['previous']['summary']['outcome']}，"
                 f"新状态 {turn['workflow']['outcome']}，补查 {turn['workflow']['used']} 次。")
            show(" ".join(turn["facts"]))
        replay(25)
        if not checkpoint("已收到 WRITE_OK，能确认前端可以读图了吗？ A 能 B 还需要同帧读取结果",{"b","不能"},
                          "写入成功只能证明写入步骤。前端读的路径和时机也会影响结果。",
                          "再向后查 10 秒，注意不能用旧的成功覆盖更新的失败。"):
            return 5
        replay(35)

        show("\n第 6 步　读 dev_assistant/review/flow.py 的 observe 和 verify。")
        save(first,sandbox/"report")
        result = run(before=src/"review/before",after=src/"review/after",context=sandbox/"report/review_context")
        show("把第一轮的真实行号带进静态评审。比较 writer.cpp 两个版本。")
        show(result["diff"])
        show("匹配的日志 " + "、".join(r["id"] for r in result["evidence"]["logs"]))
        if not checkpoint("让 persistImage 返回 false，哪个调用不应出现？输入函数名。",{"markavailable","markavailable()"},
                          "keepPending 要保留，只有写成功后才能通知前端。",
                          "还要测成功路径，保证通知在写入后发生且只发生一次。这里没有运行外部代码。"):
            return 6
        show("6 个检查点通过。现在试着不看答案，描述原始日志、模型输入和发布顺序这三者的关系。")
        return 0
