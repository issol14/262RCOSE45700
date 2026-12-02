"""Citation highlights that start and end on sentence boundaries.

A cited passage is highlighted with the boxes of the PDF blocks it draws on. In many
PDFs a block is a single line, so the boxes can start or stop in the middle of a
sentence. Here the highlight is widened, at display time only, to the start of the
sentence its first box begins in and to the end of the sentence its last box stops
in. Chunking and the index are untouched; the page's text layer is read again.

Text flows line by line down a column: the line before a line is the nearest one
directly above it in the same column (by baseline, since some fonts report boxes twice
the line height). A sentence does not go on across a page, a paragraph gap, a change of
font size or weight, a new list item or caption, a table cell, or a line that stops short
of the column's right edge (unless it ends in a comma or a connective ending).
"""
import re
import statistics

MAX_LINES = 6        # how many lines a highlight may grow by at either end

_SPACE = " \t\r\n\x01  　"
_CLOSERS = ")]}\"'”’」』》〉"
_END = re.compile(r"[.?!。]$|(?<=[가-힣])[.?!][0-9]{1,3}$")      # "있다." or "있다.19" (a footnote)
# a line that opens a new item: bullets, numbering, figure and table captions, a symbol-font bullet
_ITEM = re.compile(r"^[ \t\x01  　]*(?:[□■◦○●◎◇◆▶▷►▪▫•∙·※*\-–—ㅇŸ§❍❏➢➤✓✔]|[①-⑳⑴-⒇❶-❿]"
                   r"|\(?\d{1,2}[.)](?!\d)|\(\d{1,2}\)|<\s*(?:표|그림)|\[\s*(?:표|그림)"
                   r"|(?:그림|표|Figure|Fig\.|Table)\s*\d|[A-Za-z]\s+(?=[가-힣]))")
# a line ending like this goes on in the next line whatever its width
_GOES_ON = re.compile(r"(?:,|을|를|및|또는|지만|으며|이며|하며|하고|이고|으나|이나|는데|하여|되어|으로|에서|에게|부터|까지"
                      r"|대한|관한|위한|통한|따른|의한|있는|없는|하는|되는)$")


def _clean(c):
    return " " if not c or c in _SPACE else c[0]   # one character per char box, so text[k] is chars[k]


def page_lines(page):
    """The text lines of a page in reading order, normalized 0..1:
    [{bbox, base, size, bold, chars: [(c, x0, x1)], text, table, prev, next}]."""
    w, h = page.rect.width, page.rect.height
    if not w or not h:
        return []
    out = []
    for b in page.get_text("rawdict", sort=True)["blocks"]:
        if b.get("type") != 0:
            continue
        for ln in b["lines"]:
            spans = [s for s in ln["spans"] if s["chars"]]
            chars = [(_clean(ch["c"]), ch["bbox"][0] / w, ch["bbox"][2] / w) for s in spans for ch in s["chars"]]
            text = "".join(c for c, _, _ in chars)
            if not text.strip():
                continue
            big = max(spans, key=lambda s: len(s["chars"]))
            x0, y0, x1, y1 = ln["bbox"]
            out.append({"bbox": [x0 / w, y0 / h, x1 / w, y1 / h], "chars": chars, "text": text,
                        "base": statistics.median(ch["origin"][1] for s in spans for ch in s["chars"]) / h,
                        "size": big["size"] / h, "bold": bool(big["flags"] & 16) or "bold" in big["font"].lower(),
                        "table": False})
    try:
        tables = [[t.bbox[0] / w, t.bbox[1] / h, t.bbox[2] / w, t.bbox[3] / h] for t in page.find_tables().tables
                  if t.row_count >= 2 and t.col_count >= 2]
    except Exception:   # the table finder gives up on some drawings
        tables = []
    for ln in out:
        cx, cy = (ln["bbox"][0] + ln["bbox"][2]) / 2, ln["base"]
        ln["table"] = any(t[0] <= cx <= t[2] and t[1] <= cy <= t[3] for t in tables)
    _link(out)
    return out


def _link(lines):
    """prev / next: the line directly above / below in the same column, by baseline."""
    for ln in lines:
        ln["prev"] = ln["next"] = None
    pairs = []
    for i, b in enumerate(lines):
        best = None
        for j, a in enumerate(lines):
            s = max(a["size"], b["size"])
            d = b["base"] - a["base"]
            overlap = min(a["bbox"][2], b["bbox"][2]) - max(a["bbox"][0], b["bbox"][0])
            width = min(a["bbox"][2] - a["bbox"][0], b["bbox"][2] - b["bbox"][0])
            if j != i and 0.6 * s <= d <= 2.6 * s and overlap >= 0.5 * width and (best is None or d < best[0]):
                best = (d, j)
        if best:
            pairs.append((best[0], best[1], i))
    for d, j, i in sorted(pairs):   # nearest pairs first; a line has one line above and one below
        if lines[j]["next"] is None and lines[i]["prev"] is None:
            lines[j]["next"], lines[i]["prev"] = i, j
    steps = [lines[i]["base"] - lines[j]["base"] for d, j, i in pairs if lines[j]["next"] == i]
    for ln in lines:
        ln["step"] = statistics.median(steps) if steps else None


def ends_sentence(text):
    t = text.rstrip(_SPACE).rstrip(_CLOSERS).rstrip(_SPACE)
    return bool(_END.search(t))


def joined(lines, i, j):
    """The sentence at the end of line i goes on in line j (the line below it)."""
    if i is None or j is None or lines[i]["next"] != j:
        return False
    a, b = lines[i], lines[j]
    if a["table"] or b["table"] or ends_sentence(a["text"]) or _ITEM.match(b["text"]):
        return False
    if abs(a["size"] - b["size"]) > 0.15 * max(a["size"], b["size"]) or a["bold"] != b["bold"]:
        return False   # a heading, a caption, a footnote
    if a["step"] and b["base"] - a["base"] > 1.35 * a["step"]:
        return False   # a paragraph gap
    if _GOES_ON.search(a["text"].rstrip(_SPACE)):
        return True
    right = max(x["bbox"][2] for x in (a, b, lines[a["prev"]] if a["prev"] is not None else a,
                                       lines[b["next"]] if b["next"] is not None else b))
    char_w = (a["bbox"][2] - a["bbox"][0]) / max(1, len(a["text"].strip()))
    return a["bbox"][2] >= right - 3 * char_w   # the line runs on to the column's right edge


def _starts_at(lines, i, k):
    """A sentence starts at char k of line i."""
    text = lines[i]["text"]
    before = text[:k].strip(_SPACE)
    if before:
        m = _ITEM.match(text)   # only a bullet or a number stands before it
        # "있다. 그" starts one; "16.7" (a decimal) and "있다.19" (before the footnote number) do not
        return bool(m and not text[m.end():k].strip(_SPACE)) or (text[k - 1] in _SPACE and ends_sentence(before))
    return not joined(lines, lines[i]["prev"], i)


def _ends_at(lines, i, k):
    """A sentence ends at char k of line i."""
    text = lines[i]["text"]
    if text[k + 1:].strip(_SPACE):   # "있다. 그" ends at the full stop; "16.7" and "있다.)" do not
        return text[k + 1] in _SPACE and ends_sentence(text[:k + 1])
    return not joined(lines, i, lines[i]["next"])


def _covered(lines, rect, slack=0.002):
    """Chars (line, index) a box covers, in reading order: the line lies (mostly) inside the box
    and the char's centre is between its left and right edges."""
    x0, y0, x1, y1 = rect
    out = []
    for i, ln in enumerate(lines):
        ly0, ly1 = ln["bbox"][1], ln["bbox"][3]
        if min(ly1, y1) - max(ly0, y0) < 0.8 * (ly1 - ly0):
            continue
        for k, (c, cx0, cx1) in enumerate(ln["chars"]):
            if c.strip() and x0 - slack <= (cx0 + cx1) / 2 <= x1 + slack:
                out.append((i, k))
    return out


def _step(lines, pos, back):
    """The char before (back) or after `pos` in the flow of the text, or None."""
    i, k = pos
    if back:
        if k > 0:
            return i, k - 1
        p = lines[i]["prev"]
        return (p, len(lines[p]["chars"]) - 1) if p is not None else None
    if k + 1 < len(lines[i]["chars"]):
        return i, k + 1
    n = lines[i]["next"]
    return (n, 0) if n is not None else None


def _neighbour(lines, pos, back):
    """The nearest non-space char before or after `pos`."""
    pos = _step(lines, pos, back)
    while pos is not None and not lines[pos[0]]["chars"][pos[1]][0].strip():
        pos = _step(lines, pos, back)
    return pos


def _grow(lines, pos, shown, back):
    """Chars to add so the highlight reaching `pos` starts (back) or ends on a sentence boundary.
    Empty when it already does, or when no boundary is found within MAX_LINES lines."""
    edge = _starts_at if back else _ends_at
    if edge(lines, *pos):
        return []
    added, crossed = [], 0
    while True:
        nxt = _step(lines, pos, back)
        if nxt is None:
            return added
        crossed += nxt[0] != pos[0]
        if crossed > MAX_LINES:
            return []
        pos = nxt
        if not lines[pos[0]]["chars"][pos[1]][0].strip():
            continue
        if pos in shown:   # runs into another highlighted part: the two join up
            return added
        added.append(pos)
        if edge(lines, *pos):
            return added


def _boxes(lines, chars):
    """One box per line for a run of chars, in reading order."""
    by_line = {}
    for i, k in chars:
        by_line.setdefault(i, []).append(k)
    out = []
    for i in sorted(by_line, key=lambda i: (lines[i]["base"], lines[i]["bbox"][0])):
        ks = by_line[i]
        y0, y1 = lines[i]["bbox"][1], lines[i]["bbox"][3]
        out.append([round(min(lines[i]["chars"][k][1] for k in ks), 5), round(y0, 5),
                    round(max(lines[i]["chars"][k][2] for k in ks), 5), round(y1, 5)])
    return out


def align(lines, rects):
    """`rects` with boxes added so that every highlighted stretch starts at the start of its sentence
    and ends at its end (within the page). The given boxes stay as they are and in their order; a
    stretch's new boxes go right before the box it starts in and right after the box it ends in."""
    if not lines or not rects:
        return rects
    covers = [_covered(lines, r) for r in rects]
    shown = {c for cs in covers for c in cs}
    if not shown:
        return rects
    before, after = [[] for _ in rects], [[] for _ in rects]
    last = {c: j for j, cs in enumerate(covers) for c in cs}
    for j, cs in enumerate(covers):
        for c in cs:
            prev, nxt = _neighbour(lines, c, True), _neighbour(lines, c, False)
            if prev is None or prev not in shown:
                grown = _grow(lines, c, shown, True)
                shown.update(grown)
                before[j] += _boxes(lines, grown)
            if (nxt is None or nxt not in shown) and last[c] == j:
                grown = _grow(lines, c, shown, False)
                shown.update(grown)
                after[j] += _boxes(lines, grown)
    out = []
    for j, r in enumerate(rects):
        out += before[j] + [r] + after[j]
    return out


def measure(lines, rects):
    """(starts on a sentence start, ends on a sentence end) for a highlight; None where a box covers no text.

    The first box's first character and the last box's last character are checked: the viewer
    takes the reader to the first box."""
    if not rects:
        return None, None
    first, last = _covered(lines, rects[0]), _covered(lines, rects[-1])
    start = _starts_at(lines, *first[0]) if first else None
    end = _ends_at(lines, *last[-1]) if last else None
    return start, end
