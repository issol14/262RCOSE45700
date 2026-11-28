"""PDF → page-aware chunks with bounding boxes (PyMuPDF).

Coordinates are normalized to the page (0..1, origin top-left) so the viewer can
draw highlights at any zoom. Highlight positions always come from here, never
from the model.
"""
import re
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


def ocr_available() -> bool:
    return config.OCR != "off" and config.OCR_BIN.exists()


def _ocr_pages(doc, pnos):
    """OCR the given 0-based pages in one reader call: {pno: [(text, rect_norm)]}.

    Lines come back in the reader's reading order; neighbouring lines that sit
    directly under each other are joined into one block, so a block is roughly a
    paragraph and keeps one box for the highlight.
    """
    import json
    import subprocess
    import tempfile
    if not pnos:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for pno in pnos:
            p = f"{tmp}/{pno}.png"
            doc[pno].get_pixmap(dpi=config.OCR_DPI).save(p)
            paths.append(p)
        out = subprocess.run([str(config.OCR_BIN), *paths], capture_output=True, text=True,
                             timeout=60 + 20 * len(paths), check=True).stdout
    res = {}
    for pno, line in zip(pnos, out.splitlines()):
        lines = [(_clean(x["text"]), x["box"]) for x in json.loads(line).get("lines", [])]
        res[pno] = _join_lines([(t, b) for t, b in lines if len(t) >= 1])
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
    """
    doc = fitz.open(path)
    chunks = []
    ocr = {}
    if ocr_available():
        empty = [p.number for p in doc if len(p.get_text("text").strip()) < config.OCR_MIN_CHARS]
        ocr = _ocr_pages(doc, empty)
    for pno, page in enumerate(doc):
        buf, rects = [], []
        size = 0
        via_ocr = pno in ocr

        def flush():
            nonlocal buf, rects, size
            if buf:
                c = {"id": len(chunks), "page": pno + 1,
                     "text": "\n".join(buf), "rects": rects, "blocks": list(buf)}
                if via_ocr:
                    c["ocr"] = True
                chunks.append(c)
            buf, rects, size = [], [], 0

        for text, rect in (ocr[pno] if via_ocr else page_blocks(page)):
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
