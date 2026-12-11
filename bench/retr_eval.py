"""Retrieval-only comparison of indexing variants, no generation.

For a set (dev / eval) reports, on documents that have a text layer:
recall@1/3/5 of the gold page, MRR, and the abstain gate (top rerank score < tau)
on the answerable set and on its negative set. Results are cached per tag.

    python -m bench.retr_eval --set dev --tag base
    LB_INDEX_DIR=data/index-ctx python -m bench.retr_eval --set eval --tag ctx --exclude-qids 109-117
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from lb import config, index, retrieve
from bench.sets import load

ap = argparse.ArgumentParser()
ap.add_argument("--set", required=True)
ap.add_argument("--tag", required=True)
ap.add_argument("--tau", type=float, default=config.ABSTAIN_TAU)
ap.add_argument("--exclude-qids", default="", help="e.g. 109-117 (documents with shifted page labels)")
ap.add_argument("--conc", type=int, default=4)
args = ap.parse_args()

excl = set()
for part in filter(None, args.exclude_qids.split(",")):
    a, _, b = part.partition("-")
    excl |= set(range(int(a), int(b or a) + 1))


def run(items):
    def one(it):
        if not index.exists(it["doc_id"]) or not index.load(it["doc_id"]).chunks:
            return None
        ps = retrieve.retrieve(it["doc_id"], it["question"], top_k=10)
        return [{"page": p["chunk"]["page"], "rerank": p["rerank"]} for p in ps]
    with ThreadPoolExecutor(args.conc) as ex:
        return list(ex.map(one, items))


out_dir = config.ROOT / "results" / f"retr-{args.tag}"
out_dir.mkdir(parents=True, exist_ok=True)
items = [it for it in load(args.set) if it.get("qid") not in excl]
neg = [it for it in load(args.set + "_neg") if it.get("qid") not in excl]
res, res_neg = run(items), run(neg)
(out_dir / f"{args.set}.json").write_text(json.dumps({"pos": res, "neg": res_neg}))

n = rr = gated = 0
hits = {1: 0, 3: 0, 5: 0, 10: 0}
for it, ps in zip(items, res):
    if ps is None or not it["pages"]:
        continue
    n += 1
    pages = [p["page"] for p in ps]
    for k in hits:
        hits[k] += any(p in it["pages"] for p in pages[:k])
    rank = next((i for i, p in enumerate(pages) if p in it["pages"]), None)
    rr += 1 / (rank + 1) if rank is not None else 0
    gated += (not ps) or ps[0]["rerank"] < args.tau
nn = neg_ok = 0
for ps in res_neg:
    if ps is None:
        continue
    nn += 1
    neg_ok += (not ps) or ps[0]["rerank"] < args.tau
summary = {"set": args.set, "tag": args.tag, "index_dir": str(config.INDEX_DIR), "n": n,
           **{f"recall@{k}": round(v / n, 3) for k, v in hits.items()},
           "mrr": round(rr / n, 3), "over_abstain": round(gated / n, 3),
           "n_neg": nn, "abstain_neg": round(neg_ok / max(nn, 1), 3), "tau": args.tau}
(out_dir / f"{args.set}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
print(json.dumps(summary, ensure_ascii=False))
