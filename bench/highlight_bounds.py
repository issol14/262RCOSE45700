"""S2 count: how many citation highlights start or end in the middle of a sentence, before and after
widening them to whole sentences (lb.highlight.align). No model call: a saved run is read again.

For every citation of every answered question in a saved run (bench.run), the highlight the app
shows is rebuilt from the answer text and the cited passage of the run's retrieval cache, exactly as
the server does (lb.generate._focus_rects), and then widened as the server now does. The first box's
first character and the last box's last character are checked against the sentence boundaries of
the page's text layer (lb.highlight.measure). The cache must hold the passages' blocks.

    python -m bench.highlight_bounds --set dev --run results/s2-dev-b0 --cache results/_passages-s2 [--repeat 0]
"""
import argparse
import functools
import json
from pathlib import Path

import fitz

from bench.sets import load, pdf_path
from lb import generate, highlight

ap = argparse.ArgumentParser()
ap.add_argument("--set", required=True)
ap.add_argument("--run", required=True, help="folder of a bench.run result (<set>_r<n>.jsonl)")
ap.add_argument("--cache", required=True, help="folder of its retrieval cache (<set>_hybrid_rerank.json)")
ap.add_argument("--repeat", type=int, default=0)
ap.add_argument("--mode", default="hybrid_rerank")
args = ap.parse_args()

items = load(args.set)
passages = json.loads((Path(args.cache) / f"{args.set}_{args.mode}.json").read_text())
rows = [json.loads(line) for line in open(Path(args.run) / f"{args.set}_r{args.repeat}.jsonl")]
assert [r["qid"] for r in rows] == [it["qid"] for it in items], "the run and the set do not line up"


@functools.lru_cache(maxsize=None)
def lines_of(doc_id, page):
    with fitz.open(pdf_path(doc_id)) as pdf:
        return highlight.page_lines(pdf[page - 1])


def chars(lines, rects):
    return len({c for r in rects for c in highlight._covered(lines, r)})


count = {"answered": 0, "citations": 0, "unread": 0,
         "before": {"start_mid": 0, "end_mid": 0, "chars": 0}, "after": {"start_mid": 0, "end_mid": 0, "chars": 0}}
widened = 0
for i, (it, r) in enumerate(zip(items, rows)):
    if r.get("abstained") or not r.get("citations"):
        continue
    count["answered"] += 1
    for c in r["citations"]:
        chunk = passages[i][c["n"] - 1]["chunk"]
        if "blocks" not in chunk:
            raise SystemExit("the retrieval cache has no blocks; use one made after blocks were added to chunks")
        count["citations"] += 1
        if chunk.get("ocr"):   # no text layer: the app keeps the boxes as they are
            count["unread"] += 1
            continue
        lines = lines_of(it["doc_id"], chunk["page"])
        before = generate._focus_rects(chunk, r["text"], c["n"])
        after = highlight.align(lines, before)
        widened += len(after) != len(before)
        for key, rects in (("before", before), ("after", after)):
            start, end = highlight.measure(lines, rects)
            if start is None or end is None:
                count["unread"] += key == "before"
                continue
            count[key]["start_mid"] += not start
            count[key]["end_mid"] += not end
            count[key]["chars"] += chars(lines, rects)

n = count["citations"] - count["unread"]
print(f"{args.set} r{args.repeat}: {count['answered']} answered questions, {count['citations']} citations "
      f"({count['unread']} without a text layer), {widened} widened")
for key in ("before", "after"):
    k = count[key]
    print(f"  {key:6}  starts mid-sentence {k['start_mid']}/{n} ({k['start_mid'] / max(n, 1):.1%})   "
          f"ends mid-sentence {k['end_mid']}/{n} ({k['end_mid'] / max(n, 1):.1%})   chars highlighted {k['chars']}")
