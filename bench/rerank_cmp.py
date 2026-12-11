"""Score the same RRF candidates with two rerankers and keep the raw scores.

    LB_INDEX_DIR=data/index-ocr python -m bench.rerank_cmp --set eval --tag ocr --exclude-qids 109-117
Writes results/rerank-<tag>/<set>.json: per item the candidate pages, bge scores and Qwen3 scores.
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from lb import config, index, models, retrieve
from bench.sets import load

ap = argparse.ArgumentParser()
ap.add_argument("--set", required=True)
ap.add_argument("--tag", required=True)
ap.add_argument("--exclude-qids", default="")
ap.add_argument("--conc", type=int, default=2)
args = ap.parse_args()
excl = set()
for part in filter(None, args.exclude_qids.split(",")):
    a, _, b = part.partition("-")
    excl |= set(range(int(a), int(b or a) + 1))

QWEN = dict(url=os.environ.get("LB_QWEN_RERANK_URL", "https://endpoint.access.furiosa.dev/v1/rerank"),
            model="furiosa-ai/Qwen3-Reranker-8B", key=os.environ.get("LB_LLM_API_KEY"))


def qwen(query, passages):
    res = models._post(QWEN["url"], {"model": QWEN["model"], "query": query, "documents": passages}, QWEN["key"])
    s = np.zeros(len(passages), dtype=np.float32)
    for x in res["results"]:
        s[x["index"]] = x["relevance_score"]
    return s


def one(it):
    if not index.exists(it["doc_id"]) or not index.load(it["doc_id"]).chunks:
        return None
    idx = index.load(it["doc_id"])
    qv = models.embed([it["question"]])
    cand = retrieve._candidates(idx, [it["question"]], qv, "hybrid_rerank")[: config.TOP_RERANK_IN]
    texts = [idx.chunks[i]["text"] for i in cand]
    return {"qid": it["qid"], "gold": it["pages"], "pages": [idx.chunks[i]["page"] for i in cand],
            "chunk_ids": [int(i) for i in cand],
            "bge": models.rerank(it["question"], texts).tolist(), "qwen": qwen(it["question"], texts).tolist()}


out = config.ROOT / "results" / f"rerank-{args.tag}"
out.mkdir(parents=True, exist_ok=True)
res = {}
for s in (args.set, args.set + "_neg"):
    items = [it for it in load(s) if it.get("qid") not in excl]
    with ThreadPoolExecutor(args.conc) as ex:
        res[s] = [r for r in ex.map(one, items) if r]
(out / f"{args.set}.json").write_text(json.dumps(res))


def topk(r, key, k):
    order = np.argsort(-np.asarray(r[key]))[:k]
    return any(r["pages"][j] in r["gold"] for j in order)


pos = [r for r in res[args.set] if r["gold"]]
for key in ("bge", "qwen"):
    print(key, {k: f"{sum(topk(r, key, k) for r in pos)}/{len(pos)}" for k in (1, 3, 5)},
          "neg top score max", round(max(max(r[key]) for r in res[args.set + '_neg']), 4),
          "pos top score min", round(min(max(r[key]) for r in pos), 4))
