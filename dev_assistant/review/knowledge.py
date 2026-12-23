"""Small bilingual hybrid retriever. Cache only content-addressed vectors."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import re
import sqlite3

import httpx

from local_ai.client import HOST

EMBED = "qwen3-embedding:0.6b"


def terms(text):
    for word in re.findall(r"[A-Za-z_0-9]+|[\u4e00-\u9fff]+", text):
        if word.isascii():
            yield word.lower()
        else:
            for i in range(len(word)-1):
                yield word[i:i+2]


def chunks(files):
    out = {}
    for kind in ("design","standard","history"):
        path = f"review_context/{kind}.md"
        text = files.get(path, "")
        for part in re.split(r"(?m)^#+\s+", text):
            if not part.strip():
                continue
            name = part.split()[0]
            for i, offset in enumerate(range(0,len(part),480)):
                rid = f"{kind}/{name}/{i+1}"
                if rid in out:
                    raise ValueError("Repeated heading id in review_context")
                out[rid] = dict(id=rid, file=path, text=part[offset:offset+560].strip())
                if len(out) > 256:
                    raise ValueError("Review context exceeds 256 chunks")
                if offset + 560 >= len(part):
                    break
    return out


def vectorize(texts, cache):
    with httpx.Client(base_url=HOST, trust_env=False, follow_redirects=False, timeout=100) as client:
        tag = next(m["digest"] for m in client.get("/api/tags").raise_for_status().json()["models"]
                   if m["name"] == EMBED)
        keys = [hashlib.sha256((tag+"\n"+x).encode()).hexdigest() for x in texts]
        with closing(sqlite3.connect(cache, timeout=10)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS vectors(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            known = {k:json.loads(row[0]) for k in keys if (row := con.execute(
                "SELECT data FROM vectors WHERE id=?", (k,)).fetchone())}
            missing = [i for i,key in enumerate(keys) if key not in known]
            for start in range(0, len(missing), 16):
                batch = missing[start:start+16]
                body = dict(model=EMBED, input=[texts[i] for i in batch], truncate=False,
                            keep_alive="2m", options={"num_ctx":2048})
                data = client.post("/api/embed",json=body).raise_for_status().json()
                for i,vec in zip(batch,data["embeddings"],strict=True):
                    if not vec or not all(math.isfinite(x) for x in vec):
                        raise ValueError("Invalid embedding")
                    known[keys[i]] = vec
            con.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?)",
                            [(keys[i], json.dumps(known[keys[i]])) for i in missing])
    return [known[k] for k in keys], len(keys)-len(missing)


def retrieve(files, query, dense=False, cache=":memory:", top=4):
    docs = chunks(files)
    if not docs:
        return dict(hits=[], method="no_documents", cached=0)
    tokens = set(terms(query))
    bags = {key: Counter(terms(doc["text"])) for key,doc in docs.items()}
    n = len(docs)
    mean = sum(b.total() for b in bags.values()) / n or 1
    df = Counter(t for bag in bags.values() for t in bag)
    bm = {k:sum(math.log1p((n-df[t]+.5)/(df[t]+.5))*2.2*b[t] /
                (b[t]+1.2*(.25+.75*b.total()/mean)) for t in sorted(tokens & b.keys()))
          for k,b in bags.items()}
    rankings = [sorted((k for k in docs if bm[k]>0),key=lambda k:(-bm[k],k))]
    sim, cached, dimension = {}, 0, 0
    if dense:
        vecs,cached = vectorize(["Instruct: Retrieve code review standards and related incidents\nQuery: "+query,
                                 *[doc["text"] for doc in docs.values()]], cache)
        dimension = len(vecs[0])
        # /api/embed produces unit vectors, so dot product is cosine similarity.
        sim = {k:sum(a*b for a,b in zip(vecs[0],vec,strict=True))
               for k,vec in zip(docs,vecs[1:],strict=True)}
        rankings.append(sorted(docs, key=lambda k:(-sim[k],k)))
    score = Counter()
    for ranking in rankings:
        for rank,key in enumerate(ranking[:8],1):
            score[key] += 1/(60+rank)
    # Small deterministic re-rank: exact code identifiers break near ties.
    identifiers = set(re.findall(r"[a-zA-Z_]\w*[A-Z]\w*", query))
    for key in score:
        if identifiers & set(re.findall(r"[A-Za-z_]\w*", docs[key]["text"])):
            score[key] += .002
    hits = [dict(**docs[k], bm25=round(bm[k],4), cosine=round(sim[k],4) if dense else None,
                 score=round(score[k],6)) for k in sorted(score,key=lambda k:(-score[k],k))[:top]]
    return dict(hits=hits,method="BM25+cosine+RRF" if dense else "BM25+RRF",
                cached=cached, dimension=dimension)
