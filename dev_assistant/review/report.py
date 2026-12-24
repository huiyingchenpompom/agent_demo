"""Save an auditable review, keeping assertions separate from model hypotheses."""
import html
import json
from pathlib import Path
import re


def clean(text):
    return re.sub(r"([\[\]_*`|\\])",r"\\\1",html.escape(str(text).replace("\n"," ")))


def diagram(result):
    labels = {}
    lines = ["flowchart LR"]
    for pair in result["graph"]["full_edges"]:
        for label in pair:
            if label not in labels:
                key = "n"+str(len(labels))
                safe = re.sub(r"[^\w./: ,()-]","_",label)
                lines.append(f'    {key}["{safe}"]')
                labels[label] = key
        lines.append(f"    {labels[pair[0]]} --> {labels[pair[1]]}")
    return "\n".join(lines)+"\n"


def markdown(r):
    g,e,t,model = r["graph"],r["evidence"],r["tests"],r["review"]
    h,d = e["history"],e["design"]
    title = {"regression":"新提交引入了可复现的回归","fixed_cases":"旧版失败的样例在新版通过",
             "external_static_only":"仅静态评审，未执行外部仓库代码","unverified":"编译或执行未完成，无法验证",
             "tested_cases_pass":"已有样例通过","failures_remain":"仍有失败样例"}[t["verdict"]]
    out = ["# C++ 提交评审", "",f"**{title}**", "",
           f"范围　`{r['base'][:12]}` → `{r['head'][:12]}`　·　{r['scenario']}　·　{r['ms']} ms",
           "", "改动文件　"+"、".join(map(clean,r["changed"])), "",
           "## 1. 哪些调用可能受影响", "",
           f"新版本包含 {g['nodes']} 个函数定义和 {g['calls']} 条已解析的内部直接调用。"
           "下列路径包含旧版及新版的潜在影响，每个节点只保留一条最短路径。",""]
    if r.get("inputs"):
        out[0] = "# C++ 代码评审"
        labels = dict(before="修改前",after="修改后",context="参考资料",files="读取文件",repo="Git 仓库")
        out[5:5] = [""] + [f"- {labels[k]}　{clean('、'.join(v) if isinstance(v,list) else v)}"
                            for k,v in r["inputs"].items()]
    out += ["可能受影响的源文件　"+"、".join(map(clean,g["affected_files"])), ""]
    out += ["- "+" → ".join(map(clean,p)) for p in g["paths"][:40]]
    out += ["","完整变更见 [diff.patch](diff.patch)，调用图见 [graph.mmd](graph.mmd)。","",
            "## 2. 证据与来源","", " → ".join(f"{s['action']} ({s['origin']})" for s in r["steps"]),"",
            f"架构约束中匹配 {len(d['matched'])}/{len(d['declared'])} 条直接调用。"
            "调用关系一致仍需检查条件逻辑。",""]
    out += ["- 未匹配调用　"+clean(a)+" → "+clean(b) for a,b in d["missing"]]
    selection = r.get("log_selection")
    if selection and selection["matched"]:
        order = "时间顺序" if selection["ordering"]=="time" else "原始行序（缺少可比较的完整时间）"
        out += ["",f"共匹配 {selection['matched']} 条日志，报告保留 {len(e['logs'])} 条。"
                f"优先选不同类型的记录，同一轮按业务冲突、异常、警告、背景排序，选出后按{order}展示。",
                "日志关键词只用于筛选，不能证明因果关系。",""]
        if selection["model_input_ids"]:
            out.append("本次评审请求中的日志　"+"、".join(map(clean,selection["model_input_ids"])))
        else:
            out.append("离线模式未向模型发送日志，下列标记展示模拟选择。")
        out.append("")
    for row in e["logs"]:
        reason = selection["reasons"].get(row["id"]) if selection else None
        tag = "入选 · "+clean(reason) if reason else "仅报告"
        text = clean(json.dumps(row,ensure_ascii=False))
        if row.get("text"):
            text = "　".join(clean(row[k]) for k in ("id","time","level","event","text") if k in row)
        out.append(f"- {tag}　{text}")
    out += ["",f"检索使用 {h['method']}，向量维度 {h.get('dimension',0)}，缓存命中 {h['cached']} 项。",""]
    out += [f"- {clean(hit['id'])}　BM25 {hit['bm25']}　cos {hit['cosine']}　"
            f"融合分 {hit['score']}　{clean(hit['text'])}" for hit in h["hits"]]
    out += ["","## 3. 模型意见",""]
    if model["status"]=="ok":
        out += ["模型只提出待验证的意见。是否执行了测试，见第 4 节。",""]
        out += [f"- {title2}　{clean(model[k])}" for k,title2 in [
            ("risk","风险"),("reason","依据"),("evidence","引用"),("suggestion","设计建议"),("test","测试建议")]]
        if model["case"]:
            out += [f"- 模型选择 {clean(model['probe'])}，程序构造输入 {clean(model['case'])}"]
        if r["check"]["discrepancy"]:
            out += ["","**转人工复核。模型判断与执行证据不完全一致。**"]
    else:
        out += ["未开启模型。" if model["status"]=="disabled" else "未获得通过校验的模型意见。"]
    out += ["","## 4. 实际验证",""]
    if t["cases"]:
        out += [f"两版运行同一份 [unit.cpp](unit.cpp)。旧版 {t['runs']['old']['status']}，"
                f"新版 {t['runs']['new']['status']}。期望值由工件和代次都相等的约束计算。","",
                "| 来源 | 工件、当前工件、回复代次、当前代次 | 应接收 | 旧版 | 新版 |",
                "|---|---|---|---|---|"]
        def flag(val):
            return {True:"通过",False:"失败",None:"未完成"}[val]
        for c in t["cases"]:
            out.append(f"| {c['source']} | {', '.join(map(str,c['args']))} | "
                       f"{'是' if c['expected'] else '否'} | {flag(c.get('old'))} | {flag(c.get('new'))} |")
        for c in t["cases"]:
            if c.get("old") != c.get("new"):
                actual = lambda version: "接收" if c[version]==c["expected"] else "拒绝"
                out += ["",f"输入 {clean(c['args'])}，旧版实际{actual('old')}，新版实际{actual('new')}。"]
    else:
        out.append("外部仓库未运行测试。请在自己的受控 CI 中验证测试建议。")
    out += ["","## 5. 限制与运行记录","",f"处理建议　`{r['check']['action']}`","",
            "同名日志和图示仅作线索。动态分派、宏、信号槽和真实线程时序需结合运行时验证。",""]
    out += ["- "+clean(msg) for msg in r["warnings"]]
    out += [f"- {clean(call['model'])}　{clean(call['action'])}　{call['ms']} ms　"
            f"输入 / 输出 token　{call.get('tokens_in','?')} / {call.get('tokens_out','?')}"
            for call in r["trace"]]
    out += ["","[机器可读记录](result.json) 包含模型选择、检索片段、调用边、测试位掩码与降级记录。"]
    return "\n".join(out)+"\n"


def save(result, folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    outputs = {"report.md":markdown(result),"graph.mmd":diagram(result),"diff.patch":result["diff"],
               "result.json":json.dumps(result,indent=2,ensure_ascii=False)+"\n"}
    if result["source"]:
        outputs["unit.cpp"] = result["source"]
    for name,content in outputs.items():
        (folder/name).write_bytes(content.encode("utf8"))
