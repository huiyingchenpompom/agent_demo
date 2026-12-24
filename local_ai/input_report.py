"""Write human-readable local evidence alongside the machine-readable trace."""
import json
from pathlib import Path
from dev_assistant.review.report import clean


def save(result, path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    q = result["query"]
    out = ["# " + ("按条件查设备记录" if "counts" in result else "让本机大模型直接读一段文字"),
           "", "输入位置　" + clean(result["path"]), "", "问题　" + clean(q["question"]), ""]
    if "counts" in result:
        c = result["counts"]
        out += [f"设备　{clean(q['device'])}　帧号　{clean(q['frame']) or '不限'}　"
                f"截至 {q['at']}，向前 {q['minutes']} 分钟，包含两端。",
                "", f"共 {c['total']} 行，排除其他设备 {c['other_device']} 行、窗口外 {c['outside_window']} 行、"
                f"其他帧或无帧号 {c['other_frame']} 行。保留 {len(result['observations']['read_logs'])} 行。",
                "", "## 程序核对结果", ""]
        out.extend("- " + clean(item) for item in result["facts"])
        if "workflow" in result:
            w, selection, memory = (result[k] for k in ("workflow","selection","memory"))
            meaning = {"no_logs":"没有匹配日志","need_frame":"多帧混合，需要明确帧号",
                       "conflicting_time":"写入结果时间冲突","verify_readback":"复查发现写入成功，待核对读图",
                       "direct_match":"本次错误码已命中手册，跳过历史","exhausted":"已查可用资料",
                       "budget":"补充查询已达到预算"}
            out += ["","## 程序为什么停下来","",
                    f"{meaning[w['stop']]}。补充查询使用 {w['used']} / {w['budget']} 次。"]
            if w["remaining"]:
                out += ["","未查询　"+clean("、".join(w["remaining"]))]
            if memory["enabled"]:
                last = memory["previous"].get("summary") or {}
                out += ["",f"上次状态　{clean(last.get('outcome','没有可用快照'))}　"
                        f"本次状态　{clean(w['outcome'])}　记忆版本　{memory.get('revision','未写入')}"]
            out += ["","## 这次给模型看了什么",""]
            if result["model_input"]:
                out += ["交给模型作答的日志　"+clean("、".join(selection["eligible_sources"]))]
            else:
                out += ["未请求模型生成结论。"]
            if selection["omitted"]:
                out += ["","未入选的日志仍保留在完整时间线中　"+clean("、".join(selection["omitted"]))]
            retrieval = result["retrieval"]
            if retrieval:
                out += ["",f"手册检索　{clean(retrieval['method'])}　向量维度 {retrieval.get('dimension',0)}　"
                        f"缓存命中 {retrieval.get('cached',0)} 项。"]
        if result["missing"]:
            out += ["", "未提供　" + "、".join(result["missing"]) + "。没有使用内置资料补足。"]
        labels = dict(read_logs="时间线", read_config="首条命中记录时生效的配置",
                      search_history="更早的同类记录，仅供参考", search_manual="手册片段与排序依据")
        origins = dict(program="程序先筛选", forced="当前只允许一个工具", offline="离线顺序",
                       ollama="本机模型选择", fallback="模型未成功，程序接管")
        for i, step in enumerate(result["steps"], 1):
            action = step["action"]
            out += ["", f"## 第 {i} 步　{labels[action]}", "",
                    f"{origins[step['origin']]}，查到 {step['count']} 条。", ""]
            for row in result["observations"][action]:
                out.append("- " + "　".join(clean(row[k]) for k in
                                            ("id","time","event","key","value","text") if k in row))
                if "score" in row:
                    out.append(f"  - BM25 {row['bm25']}，余弦相似度 {row.get('cosine') if row.get('cosine') is not None else '未启用'}，"
                               f"精确命中 {clean('、'.join(row.get('matched_identifiers',[])) or '无')}，排序分 {row['score']}。")
        rows = result["observations"]["read_logs"]
        if rows:
            context = path/"review_context"
            context.mkdir(exist_ok=True)
            with (context/"events.jsonl").open("w",encoding="utf8") as f:
                for row in rows:
                    text = f"{row['time']} [{q['device']}] [{row['event']}] {row['text']}"
                    f.write(json.dumps(dict(id=row["id"],text=text),ensure_ascii=False)+"\n")
            out += ["", "## 对照 C++ 代码", "",
                    "把[筛选后的日志](review_context/events.jsonl)放进代码评审的 context 目录，"
                    "请只保留这一份日志。程序按函数名匹配，原始行号在 id 中。"]
    else:
        out += ["程序只给行号，没筛相机、时间或帧号，也没有查配置、历史和手册。", ""]
    out += ["", "## 模型意见（需要人工核实）", ""]
    opinion = result["opinion"]
    if opinion:
        out += ["- 引用　" + clean(opinion["source"]), "- 观察　" + clean(opinion["observation"]),
                "- 下一步　" + clean(opinion["next_check"]), "", "引用编号已核对。程序没有验证模型对文字的理解是否正确。"]
    elif result["mode"] == "offline":
        out.append("当前为离线模式，未调用大模型。")
    else:
        out.append("没有可用的模型意见。")
    out += ["", "## 本次运行", "", f"{result['mode']}　{result['ms']} ms", ""]
    out.extend("- " + clean(w) for w in result["warnings"])
    for t in result["trace"]:
        out.append(f"- {clean(t['model'])}　{clean(t['action'] or '未完成')}　{t['ms']} ms　"
                   f"输入 {t.get('tokens_in','?')} / 输出 {t.get('tokens_out','?')} token")
    out += ["", "[查看程序传给模型的记录和调用结果](result.json)"]
    (path/"report.md").write_text("\n".join(out)+"\n", encoding="utf8")
    (path/"result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
