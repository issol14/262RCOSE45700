"""S5 count: of the 10 table / figure questions (set `s5`), how many show a table or figure region
at the cited spot on the gold page.

Each question is asked of its document. With --generate the answer's citations are used (the
app's abstain gate applies); without it the top passage stands in for the citation and no
generation call is made. On a cited passage of a gold page, the regions the app would outline
are the tables and figures (lb.parse.page_figures) next to the blocks the claim draws on or named
by them ("[그림1]에서처럼", lb.parse.figures_near). They are computed from the PDF here, so indexes built before S5 work.
Which table is "the" evidence is not judged: the set gives the gold page, not a region.

    python -m bench.s5_regions --tag s5-dev                      # retrieval only
    python -m bench.s5_regions --tag s5-final --generate [--shots]
"""
import argparse
import asyncio
import json

import fitz

from bench.sets import load, pdf_path
from lb import config, index, parse, pipeline, retrieve

ap = argparse.ArgumentParser()
ap.add_argument("--tag", required=True)
ap.add_argument("--generate", action="store_true", help="ask the model and use its citations")
ap.add_argument("--model", default=None)
ap.add_argument("--shots", action="store_true", help="save each gold page with its outlined regions")
args = ap.parse_args()
OUT = config.ROOT / "results" / args.tag
OUT.mkdir(parents=True, exist_ok=True)


def chunk_of(doc_id, chunk_id):
    return next(c for c in index.load(doc_id).chunks if c["id"] == chunk_id)


async def one(it):
    row = {k: it[k] for k in ("qid", "type", "question", "answer", "doc_id", "pages")}
    if not index.exists(it["doc_id"]):
        return {**row, "error": "not indexed"}
    if args.generate:
        res = await pipeline.answer(it["doc_id"], it["question"], model=args.model)
        cited = [{"page": c["page"], "chunk_id": c["chunk_id"], "rects": c["rects"]} for c in res.get("citations", [])]
        row.update(abstained=res.get("abstained", False), text=res.get("text", ""))
    else:
        ps = retrieve.retrieve(it["doc_id"], it["question"])
        cited = [{"page": p["chunk"]["page"], "chunk_id": p["chunk"]["id"], "rects": p["chunk"]["rects"]} for p in ps[:1]]
    pdf = fitz.open(pdf_path(it["doc_id"]))
    try:
        for c in cited:
            figures = parse.page_figures(pdf[c["page"] - 1])
            chunk = chunk_of(it["doc_id"], c["chunk_id"])
            said = "\n".join(b for b, r in zip(chunk.get("blocks", []), chunk["rects"]) if r in c["rects"]) or chunk["text"]
            c["regions"] = parse.figures_near(c["rects"], figures, said)
        gold = [c for c in cited if c["page"] in it["pages"]]
        # chunk and rects are kept so the regions can be worked out again later without asking the model
        row.update(cited=[{"page": c["page"], "chunk_id": c["chunk_id"], "rects": c["rects"], "regions": c["regions"]} for c in cited],
                   gold_cited=bool(gold), highlighted=any(c["regions"] for c in gold))
        if args.shots and gold:
            c = gold[0]
            page = pdf[c["page"] - 1]
            w, h = page.rect.width, page.rect.height
            for x0, y0, x1, y1 in c["rects"]:
                page.draw_rect(fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h), color=(1, 0.75, 0), fill=(1, 0.9, 0.4), fill_opacity=0.35, width=0)
            for f in c["regions"]:
                x0, y0, x1, y1 = f["rect"]
                page.draw_rect(fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h), color=(0.85, 0.1, 0.1), width=2, dashes="[4] 0")
            page.get_pixmap(matrix=fitz.Matrix(1.2, 1.2)).save(OUT / f"s5-{it['qid']}.png")
    finally:
        pdf.close()
    return row


async def main():
    items = load("s5")
    rows = [await one(it) for it in items]
    (OUT / "s5.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    n = len(rows)
    gold = sum(r.get("gold_cited", False) for r in rows)
    lit = sum(r.get("highlighted", False) for r in rows)
    summary = {"n": n, "generate": args.generate, "model": (args.model or config.LLM_MODEL) if args.generate else None,
               "gold_page_cited": gold, "region_highlighted": lit,
               "by_type": {t: f"{sum(r.get('highlighted', False) for r in rows if r['type'] == t)}/{sum(r['type'] == t for r in rows)}"
                           for t in ("table", "image")}}
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False))
    for r in rows:
        print(r["qid"], r["type"], "gold" if r.get("gold_cited") else "-", "region" if r.get("highlighted") else "-",
              [(c["page"], [f["kind"] for f in c["regions"]]) for c in r.get("cited", [])])


asyncio.run(main())
