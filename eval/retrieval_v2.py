"""Offline retrieval ablation. One labelled target per query, no model or network."""
import json

from dev_assistant.review.benchmark import GOLD
from dev_assistant.review.knowledge import chunks, lexical_scores, retrieve
from dev_assistant.review.repository import FIXTURE


# These fixtures contain independent headings and labels. Keep queries out of the ranker.
DEVICE = """# D1 传输超时
相机连接超时，检查相机是否掉线，重试连接。故障 E-210。
# D2 触发信号
E-209 外部触发脉冲间隔不足，检查曝光时间和信号周期，保留原始时间戳。
# D3 控制器
E-2090 控制器连接断开，先查看状态灯，再核对相机固件。
# D4 存储配额
ENOSPC 表示写入卷可用空间不足。核对卷、配额和服务账户，重试前保留临时目录。
# D5 图像读取
读取文件失败，预览报错找不到文件，先检查文件名是否正确。
# D6 断电保护
PWR-07 控制柜供电中断时应先检查不间断电源日志。
# D7 断开连接
网络故障，设备掉线时检查交换机连接与断开记录，故障码 PWR-70。
# D8 预览黑屏
图像采集已完成，预览全黑，比较转换前后亮度。"""
DEVICE_LABELS = [
    ("相机连接超时 E-209 是什么？", "D2"),
    ("设备掉线网络故障，代码 PWR-07", "D6"),
    ("预览报错找不到文件，写入报 ENOSPC", "D4"),
    ("E-2090 控制器怎么检查", "D3"),
    ("预览全黑，怎么比较亮度？", "D8"),
    ("核对服务账户和卷配额", "D4"),
]
REVIEW = """# R1 异步回调
旧请求到达时查询已结束。清理列表，取消旧请求，拒绝旧回复。
# R2 代次校验
accept_reply 只接受与当前请求代次和工件号都相同的结果。记录拒绝的原因。
# R3 提交顺序
flush_frame 在持久化成功之前禁止调用 mark_ready，失败分支保留重试记录。
# R4 启动顺序
日志模块启动时 mark_ready 通知前端界面加载成功。
# R5 旧版实现
flush_frame_v2 预览图片加载失败，需核对缓存和线程池。
# R6 清理流程
closeSession 在会话结束时等待后台线程退出。
# R7 故障统计
旧请求失败次数按服务维度汇总。accept_reply_count 只用于统计。"""
REVIEW_LABELS = [
    ("旧请求到达时 accept_reply 怎么拒绝旧回复？", "R2"),
    ("前端界面加载成功前，flush_frame 能否调用 mark_ready？", "R3"),
    ("flush_frame 预览图片加载失败", "R3"),
    ("closeSession 线程退出", "R6"),
    ("accept_reply_count 统计", "R7"),
    ("持久化成功之前的提交顺序", "R3"),
]


def baseline(files, query):
    """The bd30934 lexical path shares unchanged BM25 math. Retain its old identifier bonus."""
    import re
    docs = chunks(files)
    bm = lexical_scores(docs, query)
    ranking = sorted((k for k in docs if bm[k] > 0), key=lambda k: (-bm[k],k))
    ids = set(re.findall(r"[a-zA-Z_]\w*[A-Z]\w*", query))
    score = {}
    for rank,k in enumerate(ranking[:8],1):
        exact = ids & set(re.findall(r"[A-Za-z_]\w*", docs[k]["text"]))
        score[k] = 1/(60+rank) + (.002 if exact else 0)
    return sorted(score, key=lambda k: (-score[k],k))[:3]


def metrics(cases, variant):
    ranks = [c[variant] for c in cases]
    n = len(ranks)
    return dict(count=n, top1=round(ranks.count(1)/n,4),
                mrr=round(sum(1/r for r in ranks if r)/n,4),
                recall_at_3=round(sum(bool(r) for r in ranks)/n,4))


def evaluate():
    original = {p.relative_to(FIXTURE).as_posix():p.read_text("utf8")
                for p in (FIXTURE/"review_context").glob("*.md")}
    groups = {"legacy": (original, GOLD)}
    for group, text, labels in (("device",DEVICE,DEVICE_LABELS), ("review",REVIEW,REVIEW_LABELS)):
        groups[group] = ({"review_context/design.md": text},
                         [(q, f"design/{label}/1") for q,label in labels])
    cases = []
    summaries = {}
    for group,(files, labels) in groups.items():
        subset = []
        for query, gold in labels:
            assert gold in chunks(files)
            old = baseline(files, query)
            result = retrieve(files, query, top=3, domain="device" if group=="device" else "review")
            new = [h["id"] for h in result["hits"]]
            subset.append(dict(group=group,query=query,gold=gold,
                               baseline=old.index(gold)+1 if gold in old else 0,
                               optimized=new.index(gold)+1 if gold in new else 0,
                               before=old,after=new))
        cases.extend(subset)
        summaries[group] = {k:metrics(subset,k) for k in ("baseline","optimized")}
    return dict(protocol="BM25 only, top 3, MRR@3, one target per query, rank 0 means missing",
                baseline=metrics(cases,"baseline"), optimized=metrics(cases,"optimized"),
                groups=summaries, cases=cases)


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
