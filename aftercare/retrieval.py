"""Read-only retrieval over a fictional set of camera support articles."""
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from unicodedata import normalize


# Query-side expansion only. The evidence remains verbatim.
_PHRASES = {
    "黑屏": ("黑屏", "黑图", "全黑", "一片黑", "黑画面", "画面黑", "图像黑"),
    "无图": ("无图", "无画面", "没画面", "没有画面", "没有图", "没图", "不出图", "不显示图",
           "没出图", "采不到", "采集不到", "取不到", "看不到图", "看不到画面", "不出画面",
           "没有图像", "无图像", "图像不显示", "无信号"),
    "掉帧": ("掉帧", "丢帧", "帧号不连续", "帧号跳", "帧号缺", "跳帧", "漏帧", "卡顿", "丢图"),
    "丢包": ("丢包", "缺包", "包丢失"),
    "不识别": ("不识别", "识别不到", "无法识别", "搜不到", "搜索不到", "找不到相机",
             "找不到设备", "检测不到设备", "枚举失败", "无法枚举", "设备列表为空"),
    "离线": ("离线", "掉线", "断连", "连不上", "连接不上", "连接失败", "无法连接"),
    "触发": ("触发", "脉冲", "上升沿", "下降沿", "频闪信号"),
    "偏色": ("偏色", "色偏", "颜色不对", "颜色异常", "发绿", "发红", "发蓝", "偏绿", "偏红", "偏蓝"),
    "白平衡": ("白平衡", "白平横"),
}
_CAMERA = re.compile(r"vision[- ]?[a-z]+\d+")
_FIRMWARE = re.compile(
    r"(?:固件(?:版本)?|版本|firmware|fw)\s*[:=是为]?\s*v?(\d+(?:\.\d+)*)"
)
_TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")


def _normalize(text: str) -> str:
    return normalize("NFKC", text).casefold().strip()


def _tokens(text: str) -> list[str]:
    terms = []
    for word in _TOKEN.findall(_normalize(text)):
        if word.isascii():
            terms.append(word)
        else:
            terms.extend(word[i:i + 2] for i in range(len(word) - 1))
    return terms


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    text: str
    model: str
    version: str


_ARTICLES = tuple(Article(**item) for item in json.loads(
    Path(__file__).with_name("manuals.json").read_text(encoding="utf-8")
))
# The short heading occurs twice in the index only. This favors the subject
# of the article over incidental matches in instructions.
_INDEX = {a: Counter(_tokens(f"{a.title} {a.title} {a.text}")) for a in _ARTICLES}
_DF = Counter(t for bag in _INDEX.values() for t in bag)
_MEAN = sum(bag.total() for bag in _INDEX.values()) / len(_INDEX)
_SYMPTOMS = {t for key in _PHRASES for t in _tokens(key)}


def _bm25(bag: Counter, terms: set[str]) -> float:
    k1, b = 1.2, .75
    length = 1 - b + b * bag.total() / _MEAN
    result = 0.0
    for term in sorted(terms.intersection(bag)):
        tf = bag[term]
        idf = math.log1p((len(_INDEX) - _DF[term] + .5) / (_DF[term] + .5))
        result += idf * tf * (k1 + 1) / (tf + k1 * length)
    return result


def conflicting_scope(model, version, query):
    q = _normalize(query)
    cameras = {re.sub(r"^vision[- ]?", "VISION-", c).upper() for c in _CAMERA.findall(q)}
    return bool(cameras - {model} or set(_FIRMWARE.findall(q)) - {version})


def _rank(model: str, version: str, query: str, limit: int = 3, *,
          scoped: bool = True, expand: bool = True) -> list[dict]:
    """Evaluation alone may disable a stage. The service only uses search()."""
    q = _normalize(query)
    model, version = model.strip().upper(), version.strip()
    if not q or limit < 1:
        return []
    if scoped and conflicting_scope(model, version, q):
        return []

    terms = set(_tokens(q))
    if expand:
        for label, variants in _PHRASES.items():
            if any(phrase in q for phrase in variants):
                terms.update(_tokens(label))

    hits = []
    for article, bag in _INDEX.items():
        if scoped and (model, version) != (article.model, article.version):
            continue
        if not terms.intersection(_tokens(article.title), _SYMPTOMS):
            continue
        score = _bm25(bag, terms)
        if score >= 1.5:
            hits.append({**vars(article), "score": round(score, 5)})
    return sorted(hits, key=lambda hit: (-hit["score"], hit["id"]))[:limit]


def search(model: str, version: str, query: str, limit: int = 3) -> list[dict]:
    """Return ranked, version-matched manual extracts, or [] for no evidence."""
    return _rank(model, version, query, limit)
