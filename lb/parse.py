"""PDF → page-aware chunks with bounding boxes (PyMuPDF).

Coordinates are normalized to the page (0..1, origin top-left) so the viewer can
draw highlights at any zoom. Highlight positions always come from here, never
from the model.
"""
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import fitz  # PyMuPDF

from . import config


def _clean(s: str) -> str:
    s = s.replace(" ", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def page_blocks(page):
    """Text blocks of one page in reading order: [(text, rect_norm)]."""
    w, h = page.rect.width, page.rect.height
    out = []
    for b in page.get_text("blocks", sort=True):
        x0, y0, x1, y1, text, _no, btype = b[:7]
        if btype != 0:
            continue
        text = _clean(text)
        if len(text) < 2:
            continue
        out.append((text, [max(0, x0 / w), max(0, y0 / h), min(1, x1 / w), min(1, y1 / h)]))
    return out


def _area(r):
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _inside(inner, outer, slack=0.01):
    return inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack


# "그림 1", "[표3]", "Figure 2": the label a caption gives a figure and a sentence uses to point at it
_LABEL = re.compile(r"(?<![가-힣A-Za-z])(그림|표|Figure|Fig\.?|Table)\s*(\d+)")


def figure_labels(text):
    """The figure labels named in a text, as {"그림1", "표3"} (Figure / Fig. count as 그림, Table as 표)."""
    return {("표" if k in ("표", "Table") else "그림") + n for k, n in _LABEL.findall(text or "")}


def page_figures(page):
    """S5: tables and figures of one page, [{kind, rect}] with rect normalized [x0, y0, x1, y1].

    Tables are what PyMuPDF's table finder returns; figures are raster images and clusters of
    vector drawing (charts) that take a fair part of the page and are not mostly text (a framed
    paragraph is not a figure). The content of a figure is not interpreted. The table finder takes
    30–100 ms a page, so this runs for the pages an answer cites, not for every page at indexing."""
    w, h = page.rect.width, page.rect.height
    if not w or not h:
        return []
    blocks = [([b[0] / w, b[1] / h, b[2] / w, b[3] / h], b[4]) for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    texts = [r for r, _ in blocks]
    found = []

    def add(box, kind):
        r = [max(0.0, box[0] / w), max(0.0, box[1] / h), min(1.0, box[2] / w), min(1.0, box[3] / h)]
        if r[2] - r[0] < 0.12 or r[3] - r[1] < 0.04 or _area(r) < 0.015 or _area(r) > 0.9:
            return
        if kind != "table":
            covered = sum(_area([max(r[0], t[0]), max(r[1], t[1]), min(r[2], t[2]), min(r[3], t[3])]) for t in texts)
            if covered > 0.45 * _area(r):
                return
        found.append({"kind": kind, "rect": [round(v, 4) for v in r]})

    try:
        for t in page.find_tables().tables:
            if t.row_count >= 2 and t.col_count >= 2:
                add(t.bbox, "table")
    except Exception:   # the table finder gives up on some drawings; the page still has its text
        pass
    for im in page.get_image_info():
        add(im["bbox"], "image")
    try:
        for r in page.cluster_drawings():
            add(tuple(r), "chart")
    except Exception:
        pass
    keep = []
    for f in sorted(found, key=lambda f: _area(f["rect"]), reverse=True):
        if not any(_inside(f["rect"], k["rect"]) for k in keep):
            keep.append(f)
    for f in keep:   # a caption right above or below gives the figure its label
        x0, y0, x1, y1 = f["rect"]
        for r, text in blocks:
            beside = min(r[2], x1) - max(r[0], x0) > 0 and (0 <= y0 - r[3] < 0.03 or 0 <= r[1] - y1 < 0.03)
            labels = figure_labels(text.split("\n")[0]) if beside else set()
            if labels:
                f["label"] = sorted(labels)[0]
                break
    return keep


def figures_near(rects, figures, text=""):
    """The figures a passage speaks for: those its blocks sit in (table cells, chart labels) or right
    above or below (a caption), and those it names by their caption's label ("[그림1]에서처럼")."""
    named = figure_labels(text)
    out = []
    for f in figures:
        if f.get("label") in named:
            out.append(f)
            continue
        x0, y0, x1, y1 = f["rect"]
        for r in rects:
            overlap_x = min(r[2], x1) - max(r[0], x0)
            inside = overlap_x > 0 and min(r[3], y1) - max(r[1], y0) > 0
            caption = overlap_x > 0.5 * min(r[2] - r[0], x1 - x0) and (0 <= y0 - r[3] < 0.03 or 0 <= r[1] - y1 < 0.03)
            if inside or caption:
                out.append(f)
                break
    return out


_kiwi = None


def index_text(text: str) -> str:
    """Text used for search only (embedding, BM25, optionally the reranker); the shown text stays.

    PDFs exported from slides lose spaces between Korean words ("관련문서검색") and
    vertical banners come out one syllable per line. Both hurt matching, so:
    runs of 3+ single-syllable Hangul lines are joined, and Hangul runs of
    INDEX_SPACE_MIN+ syllables without a space are re-spaced with Kiwi.
    """
    global _kiwi
    if not config.INDEX_NORMALIZE:
        return text
    lines, out, run = text.split("\n"), [], []
    for ln in lines + [None]:
        if ln is not None and re.fullmatch(r"[가-힣]", ln.strip()):
            run.append(ln.strip())
            continue
        if len(run) >= 3:
            out.append("".join(run))
        else:
            out += run
        run = []
        if ln is not None:
            out.append(ln)
    s = "\n".join(out)
    if config.INDEX_SPACE_MIN:
        pat = re.compile(r"[가-힣]{%d,}" % config.INDEX_SPACE_MIN)
        if pat.search(s):
            if _kiwi is None:
                from kiwipiepy import Kiwi
                _kiwi = Kiwi()
            s = pat.sub(lambda m: _kiwi.space(m.group(0), reset_whitespace=False), s)
    return s


def ocr_available() -> bool:
    return config.OCR != "off" and config.OCR_BIN.exists()


def _ocr_start(doc, pnos, pool, tmp):
    """Start OCR of the given 0-based pages: {pno: (job, i)}, where job.result()[i] is the page's
    blocks [(text, rect_norm)] (a page the reader gave nothing back for has no i'th entry).

    The pages are drawn here, in this thread (PyMuPDF is not for several threads), into `tmp`; each
    run of them goes to a reader process as soon as it is drawn, up to OCR_PROCS at once on `pool`.
    A page reads the same whichever process reads it.
    """
    size = max(1, min(16, -(-len(pnos) // config.OCR_PROCS)))
    started = {}
    for k in range(0, len(pnos), size):
        run = pnos[k:k + size]
        paths = []
        for pno in run:
            p = f"{tmp}/{pno}.png"
            doc[pno].get_pixmap(dpi=config.OCR_DPI).save(p)
            paths.append(p)
        job = pool.submit(_read_pages, paths)
        started.update({pno: (job, i) for i, pno in enumerate(run)})
    return started


def _read_pages(paths):
    """One reader call over page images: their blocks, in order.

    Lines come back in the reader's reading order; neighbouring lines that sit
    directly under each other are joined into one block, so a block is roughly a
    paragraph and keeps one box for the highlight.
    """
    out = subprocess.run([str(config.OCR_BIN), *paths], capture_output=True, text=True,
                         timeout=60 + 20 * len(paths), check=True).stdout
    res = []
    for line in out.splitlines():
        lines = [(_clean(x["text"]), x["box"]) for x in json.loads(line).get("lines", [])]
        res.append(_join_lines([(t, b) for t, b in lines if len(t) >= 1]))
    return res


def _join_lines(lines):
    blocks = []
    for text, box in lines:
        if blocks:
            btext, b = blocks[-1]
            h = max(box[3] - box[1], 1e-3)
            gap = box[1] - b[3]
            overlap = min(b[2], box[2]) - max(b[0], box[0])
            if -0.5 * h <= gap <= 0.9 * h and overlap > 0:
                blocks[-1] = (btext + "\n" + text,
                              [min(b[0], box[0]), min(b[1], box[1]), max(b[2], box[2]), max(b[3], box[3])])
                continue
        blocks.append((text, list(box)))
    return [(t, [max(0.0, r[0]), max(0.0, r[1]), min(1.0, r[2]), min(1.0, r[3])])
            for t, r in blocks if len(t) >= 2]


def text_ratio(doc) -> float:
    """Average extracted characters per page; near zero means a scanned PDF."""
    n = max(1, doc.page_count)
    return sum(len(p.get_text("text").strip()) for p in doc) / n


def chunk_pdf(path, on_page=None):
    """Return list of chunks: {id, page (1-based), text, rects, blocks}.

    `blocks[i]` is the text behind `rects[i]`, used to narrow a highlight to the
    blocks an answer sentence actually draws on.

    Blocks are merged within a page until ~CHUNK_CHARS. Chunks never cross a
    page, so every citation maps to exactly one page.

    Pages without a text layer are read by OCR in other processes while the
    pages that have one are read here; the chunks come out in page order.
    """
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(config.OCR_PROCS) as pool:
        return _chunk_pages(path, on_page, pool, tmp)


def _chunk_pages(path, on_page, pool, tmp):
    doc = fitz.open(path)
    chunks = []
    ocr = {}
    if ocr_available():
        empty = [p.number for p in doc if len(p.get_text("text").strip()) < config.OCR_MIN_CHARS]
        ocr = _ocr_start(doc, empty, pool, tmp)
    for pno, page in enumerate(doc):
        buf, rects = [], []
        size = 0
        read = None
        if pno in ocr:
            job, i = ocr[pno]
            done = job.result()
            read = done[i] if i < len(done) else None
        via_ocr = read is not None

        def flush():
            nonlocal buf, rects, size
            if buf:
                text = "\n".join(buf)
                c = {"id": len(chunks), "page": pno + 1,
                     "text": text, "rects": rects, "blocks": list(buf)}
                it = index_text(text)
                if it != text:
                    c["index_text"] = it
                if via_ocr:
                    c["ocr"] = True
                chunks.append(c)
            buf, rects, size = [], [], 0

        for text, rect in (read if via_ocr else page_blocks(page)):
            pieces = [text]
            if len(text) > config.CHUNK_CHARS * 1.5:
                # split very long blocks at sentence-like boundaries
                pieces, cur = [], ""
                for part in re.split(r"(?<=[.다요])\s+", text):
                    if cur and len(cur) + len(part) > config.CHUNK_CHARS:
                        pieces.append(cur)
                        cur = ""
                    cur = (cur + " " + part).strip()
                if cur:
                    pieces.append(cur)
            for piece in pieces:
                if size and size + len(piece) > config.CHUNK_CHARS:
                    flush()
                buf.append(piece)
                rects.append(rect)
                size += len(piece)
        flush()
        if on_page:
            on_page(pno + 1, doc.page_count)
    n_pages = doc.page_count
    doc.close()
    return chunks, n_pages
