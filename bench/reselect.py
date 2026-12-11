"""Re-point the citations of a finished run offline (S2 citation experiment, 11/28).

Only the [n] numbers change, so the answer text and its correctness judgment carry over
and both arms are compared on the very same generations. Rows whose citations moved need
their citation support judged again; everything else keeps its judgments.

usage:
  python -m bench.reselect results/<tag>/eval_r0.judged.jsonl --set eval --margin 0.1 \
         --out results/<tag>-rs [--cache _passages] [--neighbors]
  python -m bench.judge results/<tag>-rs/changed_r0.jsonl            # support of moved rows
  python -m bench.reselect --merge results/<tag>-rs
"""
import argparse
import json
from pathlib import Path

from lb import config, generate, retrieve
from bench.sets import load


def read(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def write(p, rows):
    Path(p).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def reselect(path, set_name, margin, out, cache, neighbors):
    rows = read(path)
    items = load(set_name)
    assert [r["qid"] for r in rows] == [it["qid"] for it in items], "run rows are not in set order"
    passages = json.loads((config.ROOT / "results" / cache / f"{set_name}_hybrid_rerank.json").read_text())
    run = Path(path).name.split("_r")[1].split(".")[0]
    kept, changed = [], []
    for r, ps in zip(rows, passages):
        if r.get("gate") or r["abstained"] or not r.get("citations"):
            kept.append(r)
            continue
        if neighbors:
            ps = retrieve.add_page_neighbors(ps, r["doc_id"])
        text, moved = generate.reselect_citations(r["text"], ps, margin)
        if not moved:
            kept.append(r)
            continue
        cites = generate.parse_citations(text, ps)
        for c in cites:
            c.pop("rects", None)
        r2 = {**r, "text": text, "citations": cites, "reselected": moved,
              "citations_before": [c["page"] for c in r["citations"]]}
        r2.pop("j_support", None)
        kept.append(r2)
        changed.append({k: v for k, v in r2.items() if not k.startswith("j_")})
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write(out / f"{set_name}_r{run}.pre.jsonl", kept)
    write(out / f"changed_r{run}.jsonl", changed)
    (out / "reselect.json").write_text(json.dumps(
        {"source": str(path), "margin": margin, "neighbors": neighbors, "cache": cache}, indent=1))
    print(f"{out}  run {run}: {len(changed)} of {len(rows)} rows moved a citation", flush=True)


def merge(out):
    out = Path(out)
    for pre in sorted(out.glob("*_r*.pre.jsonl")):
        run = pre.name.split("_r")[1].split(".")[0]
        judged = out / f"changed_r{run}.judged.jsonl"
        sup = {r["qid"]: r.get("j_support") for r in read(judged)} if judged.exists() else {}
        rows = []
        for r in read(pre):
            if r.get("reselected"):
                if sup.get(r["qid"]) is None:
                    raise SystemExit(f"run {run} qid {r['qid']}: moved but not judged ({judged})")
                r["j_support"] = sup[r["qid"]]
            rows.append(r)
        write(Path(str(pre).replace(".pre.jsonl", ".judged.jsonl")), rows)
        print(f"merged {pre.name}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?")
    ap.add_argument("--set", default="eval")
    ap.add_argument("--margin", type=float, default=config.CITE_RESELECT_MARGIN)
    ap.add_argument("--out")
    ap.add_argument("--cache", default="_passages")
    ap.add_argument("--neighbors", action="store_true")
    ap.add_argument("--merge")
    a = ap.parse_args()
    if a.merge:
        merge(a.merge)
    else:
        reselect(a.path, a.set, a.margin, a.out, a.cache, a.neighbors)
