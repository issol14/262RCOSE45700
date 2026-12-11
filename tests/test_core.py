"""Parsing, indexing, retrieval, citations: the parts the benchmark numbers rest on."""
import asyncio

import numpy as np

from lb import generate, index, pipeline, retrieve
from lb.index import BM25
from lb.parse import chunk_pdf

from .conftest import make_table_pdf


def test_chunks_stay_on_one_page_and_carry_normalized_boxes(pdf):
    chunks, n_pages = chunk_pdf(pdf)
    assert n_pages == 3
    assert [c["page"] for c in chunks] == sorted(c["page"] for c in chunks)
    assert {c["page"] for c in chunks} == {1, 2, 3}
    for c in chunks:
        assert len(c["rects"]) == len(c["blocks"]) >= 1
        for x0, y0, x1, y1 in c["rects"]:
            assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    assert "TTFT" in next(c["text"] for c in chunks if c["page"] == 2)


def test_bm25_prefers_the_passage_that_holds_the_query_terms():
    docs = [index.tokenize(t) for t in ("리랭킹은 후보 문단의 순위를 다시 매긴다", "배치 크기와 처리량", "첫 토큰 시간 TTFT")]
    scores = BM25(docs).scores(index.tokenize("리랭킹 순위"))
    assert int(np.argmax(scores)) == 0 and scores[1] == 0


def test_rrf_rewards_agreement_between_rankings():
    assert retrieve._rrf([[3, 1, 2], [1, 3, 2]])[:2] in ([1, 3], [3, 1])
    assert retrieve._rrf([[5, 1], [1, 9], [1, 5]])[0] == 1


def test_retrieval_returns_the_page_that_answers(pdf):
    index.build("t-retr", pdf)
    top = retrieve.retrieve("t-retr", ["TTFT는 무엇인가요?"])
    assert top[0]["chunk"]["page"] == 2 and top[0]["rerank"] is not None
    many = retrieve.retrieve_many(["t-retr"], ["배치 크기를 키우면?"])
    assert many[0]["chunk"]["page"] == 3 and many[0]["doc_id"] == "t-retr"


def _passages(*texts):
    return [{"chunk": {"id": i, "page": i + 1, "text": t, "rects": [[0.1, 0.1, 0.9, 0.2]], "blocks": [t]}, "rerank": 0.9}
            for i, t in enumerate(texts)]


def test_citations_only_point_at_supplied_passages():
    ps = _passages("가", "나")
    cites = generate.parse_citations("첫 문장 [1]. 둘째 [2][1]. 없는 번호 [7].", ps)
    assert [c["n"] for c in cites] == [1, 2] and [c["page"] for c in cites] == [1, 2]


def test_foreign_citation_marks_fold_into_ours():
    assert generate.normalize_citations("답이다【2†L3-L5】.", 3) == "답이다[2]."
    assert generate.normalize_citations("답【1】 그리고 【9†x】", 3) == "답[1] 그리고 【9†x】"
    assert generate.normalize_citations("그대로 [1]", 3) == "그대로 [1]"


def test_document_footnote_marks_cannot_pose_as_citations():
    user = generate.build_user("질문", _passages("본문 [6] 각주 표시"))
    assert "(6)" in user and "[6]" not in user and "[1] (p.1)" in user


def test_abstain_is_the_bare_word_only():
    assert generate.is_abstain('"미확인"') and generate.is_abstain("미확인.")
    assert not generate.is_abstain("미확인이라고 볼 수도 있지만 문서 3쪽에 따르면 값은 12이며 조건은 다음과 같다 [1].")


def test_gate_abstains_without_calling_the_generator(pdf, llm):
    index.build("t-gate", pdf)
    res = asyncio.run(pipeline.answer("t-gate", "zzzz qqqq xxxx"))
    assert res["abstained"] and res["gate"] and res["text"] == generate.ABSTAIN and llm.calls == []


def test_answer_cites_and_keeps_bench_prompt_shape(pdf, llm):
    index.build("t-ans", pdf)
    llm.reply = "첫 토큰까지 걸린 시간이다 [1]."
    res = asyncio.run(pipeline.answer("t-ans", "TTFT는 첫 토큰이 나올 때까지 걸린 시간인가요?"))
    assert not res["abstained"] and res["citations"][0]["page"] == 2
    system, user = llm.calls[0]["messages"]
    assert system["content"] == generate.SYSTEM and isinstance(user["content"], str)
    assert user["content"].startswith("[문단]\n[1] (p.2)")


def test_selection_question_is_not_rewritten_from_the_chat(pdf, llm):
    index.build("t-sel", pdf)
    llm.reply = "첫 토큰 시간이다 [1]."
    sel = {"page": 2, "text": "TTFT는 첫 토큰이 나올 때까지 걸린 시간이다.", "rects": [[0.1, 0.1, 0.9, 0.2]]}
    res = asyncio.run(pipeline.answer(["t-sel"], "이게 무슨 뜻이에요?", selection=sel,
                                      history=[("리랭킹이 뭐예요?", "순위를 다시 매긴다 [1].")]))
    assert res["standalone"] is None and len(llm.calls) == 2       # classifier and answer, no contextualize
    assert res["retrieved"][0]["page"] == 2


def test_region_question_skips_the_gate_and_sends_the_image(pdf, llm):
    index.build("t-reg", pdf)
    llm.reply = "표의 값은 12다."
    sel = {"page": 3, "text": "", "rects": [[0.1, 0.1, 0.5, 0.3]]}
    res = asyncio.run(pipeline.answer(["t-reg"], "zzzz qqqq", selection=sel, region_image="data:image/jpeg;base64,AAAA",
                                      model="vl"))
    assert not res["gate"] and not res["abstained"]
    content = llm.calls[-1]["messages"][1]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg") and "p.3" in content[0]["text"]
    assert llm.calls[-1]["model"] == "vl"


def test_ocr_lines_join_into_paragraph_blocks():
    from lb.parse import _join_lines
    lines = [("첫 줄", [0.1, 0.10, 0.8, 0.12]), ("이어진 줄", [0.1, 0.125, 0.7, 0.145]),
             ("떨어진 문단", [0.1, 0.40, 0.6, 0.42]), ("옆 칸", [0.85, 0.425, 0.95, 0.445])]
    blocks = _join_lines(lines)
    assert [t for t, _ in blocks] == ["첫 줄\n이어진 줄", "떨어진 문단", "옆 칸"]
    assert blocks[0][1] == [0.1, 0.10, 0.8, 0.145]


def test_page_without_text_layer_is_read_by_ocr(tmp_path, monkeypatch):
    import fitz
    import pytest
    from lb import config, parse
    if not (config.DATA / "bin" / "vision_ocr").exists():
        pytest.skip("macOS Vision reader not built (tools/vision_ocr.swift)")
    src = fitz.open()
    p = src.new_page()
    p.insert_textbox(fitz.Rect(60, 80, 540, 200), "후계농 자금과 타 자금을 함께 쓰면 우대보증은 적용되지 않는다.",
                     fontname="korea", fontsize=16)
    pix = p.get_pixmap(dpi=150)
    img = fitz.open()
    img.new_page(width=p.rect.width, height=p.rect.height).insert_image(p.rect, pixmap=pix)
    path = tmp_path / "scan.pdf"
    img.save(path)
    monkeypatch.setattr(config, "OCR", "auto")
    monkeypatch.setattr(config, "OCR_BIN", config.DATA / "bin" / "vision_ocr")
    chunks, n = parse.chunk_pdf(path)
    assert n == 1 and chunks and chunks[0]["ocr"] and chunks[0]["page"] == 1
    assert "우대보증" in chunks[0]["text"]
    assert all(0 <= v <= 1 for r in chunks[0]["rects"] for v in r)


def test_index_text_joins_vertical_syllables_and_respaces_only_when_on(monkeypatch):
    from lb import config
    from lb.parse import index_text
    raw = "달\n라\n지\n는\n세\n금\n관련문서검색과\nRetrieval-Augmented"
    monkeypatch.setattr(config, "INDEX_NORMALIZE", False)
    assert index_text(raw) == raw
    monkeypatch.setattr(config, "INDEX_NORMALIZE", True)
    monkeypatch.setattr(config, "INDEX_SPACE_MIN", 6)
    out = index_text(raw)
    assert out.splitlines()[0].replace(" ", "") == "달라지는세금"
    assert "관련 문서" in out and "Retrieval-Augmented" in out


def test_reranker_defaults_to_qwen_on_the_endpoint_with_the_llm_key():
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LB_RERANK", "LB_QWEN_RERANK"))}
    code = "from lb import config as c; print(c.RERANKER, c.RERANK_URL, c.REMOTE_RERANK_MODEL, c.RERANK_API_KEY == 'k-test')"
    # an .env that names the bge endpoint must not redirect the Qwen reranker there
    out = subprocess.run([sys.executable, "-c", code], env={**env, "LB_RERANK_URL": "http://bge.example/v1/rerank", "LB_LLM_API_KEY": "k-test"},
                         capture_output=True, text=True, check=True).stdout.split()
    assert out == ["qwen", "https://endpoint.access.furiosa.dev/v1/rerank", "furiosa-ai/Qwen3-Reranker-8B", "True"]
    bge = subprocess.run([sys.executable, "-c", "from lb import config as c; print(c.RERANKER, c.RERANK_URL, c.REMOTE_RERANK_MODEL)"],
                         env={**env, "LB_RERANKER": "bge", "LB_RERANK_URL": "http://bge.example/v1/rerank"},
                         capture_output=True, text=True, check=True).stdout.split()
    assert bge == ["bge", "http://bge.example/v1/rerank", "furiosa-ai/bge-reranker-v2-m3"]


def test_page_neighbours_are_the_chunks_across_the_page_edge(monkeypatch):
    chunks = [{"id": 0, "page": 1, "text": "a"}, {"id": 1, "page": 1, "text": "b"},
              {"id": 2, "page": 2, "text": "c"}, {"id": 3, "page": 2, "text": "d"}, {"id": 4, "page": 3, "text": "e"}]
    monkeypatch.setattr(index, "load", lambda d: type("I", (), {"chunks": chunks})())
    ps = [{"chunk": chunks[1], "rerank": 0.9}, {"chunk": chunks[2], "rerank": 0.5}]
    out = retrieve.add_page_neighbors(ps, "doc")
    assert out[:2] == ps    # retrieved passages keep their numbers
    # chunk 1 ends page 1 -> chunk 2 (already there); chunk 2 starts page 2 -> chunk 1 (there)
    assert len(out) == 2
    out = retrieve.add_page_neighbors([{"chunk": chunks[3], "rerank": 0.9}], "doc")
    assert [(p["chunk"]["id"], p["rerank"], p.get("neighbor")) for p in out] == [(3, 0.9, None), (4, None, True)]


def test_citation_moves_only_when_another_passage_clearly_supports_the_claim(monkeypatch):
    from lb import models
    ps = [{"chunk": {"id": i, "page": i + 1, "text": t}} for i, t in enumerate(["표지", "금융업 정의", "금융업 정의 반복"])]
    scores = {"금융업은 자금 여수신 활동이다": [0.1, 0.9, 0.85], "이 문단은 표지 설명이다": [0.8, 0.2, 0.1]}
    monkeypatch.setattr(models, "rerank", lambda q, docs: scores[q])
    text = "금융업은 자금 여수신 활동이다 [1]. 이 문단은 표지 설명이다 [1]."
    out, moved = generate.reselect_citations(text, ps, margin=0.1)
    assert out == "금융업은 자금 여수신 활동이다 [2]. 이 문단은 표지 설명이다 [1]." and moved == 1
    # within the margin (0.9 vs 0.85) the model's choice stays
    out, moved = generate.reselect_citations("금융업은 자금 여수신 활동이다 [3].", ps, margin=0.1)
    assert out == "금융업은 자금 여수신 활동이다 [3]." and moved == 0


def test_a_table_is_found_and_only_the_blocks_beside_it_point_at_it(tmp_path):
    import fitz
    from lb.parse import figures_near, page_blocks, page_figures
    page = fitz.open(make_table_pdf(tmp_path / "표.pdf"))[0]
    figures = page_figures(page)
    assert [f["kind"] for f in figures] == ["table"]
    x0, y0, x1, y1 = figures[0]["rect"]
    assert abs(x0 - 60 / 595) < 0.02 and abs(y0 - 325 / 842) < 0.02 and abs(x1 - 540 / 595) < 0.02 and abs(y1 - 445 / 842) < 0.02
    near = {text.split()[0]: bool(figures_near([rect], figures)) for text, rect in page_blocks(page)}
    assert near["표"] and near["2020년"]                  # the caption right above, a cell inside
    assert not near["본문"] and not near["맺음말"]          # paragraphs well away from it


def test_a_passage_that_names_a_table_by_its_caption_points_at_it(tmp_path):
    import fitz
    from lb.parse import figure_labels, figures_near, page_figures
    figures = page_figures(fitz.open(make_table_pdf(tmp_path / "표.pdf"))[0])
    assert figures[0].get("label") == "표1"             # from the caption right above it
    far = [[0.1, 0.83, 0.9, 0.9]]                        # the closing paragraph, well below the table
    assert figures_near(far, figures, "[표 1]에서 보듯 시장이 커졌다")
    assert not figures_near(far, figures, "그림 1에서 보듯") and not figures_near(far, figures, "목표 1개, 대표 1명")
    assert figure_labels("Figure 2와 <그림3>, Table 4") == {"그림2", "그림3", "표4"}


def _lines_page(rows, size=12, step=18, top=100):
    """A page with each (x, text[, size]) row written as one line, one under the other."""
    import fitz
    page = fitz.open().new_page()
    y = top
    for row in rows:
        if row is None:          # an empty line: a paragraph gap
            y += step
            continue
        x, text, *rest = row
        page.insert_text((x, y), text, fontname="korea", fontsize=rest[0] if rest else size)
        y += step
    return page


def _x_of(line, word, end=False):
    """Normalized left (or right) edge of `word` in a line."""
    k = line["text"].index(word) + (len(word) - 1 if end else 0)
    return line["chars"][k][2 if end else 1]


def test_a_highlight_grows_to_the_sentence_it_starts_and_ends_in():
    from lb import highlight
    page = _lines_page([(60, "첫 문장은 끝난다. 둘째 문장은 비율이 16.7%인 데서 시작해"),
                        (60, "다음 줄로 이어지고 그다음 줄까지 계속 이어져서 꽤 길게 쓰여"),
                        (60, "있는 편인데 마침내 여기에서 끝난다. 셋째 문장은 따로 시작해"),
                        (60, "마지막 줄에서 끝난다.")])
    lines = highlight.page_lines(page)
    middle = lines[1]["bbox"]                      # a block that is one line, in the middle of a sentence
    assert highlight.measure(lines, [middle]) == (False, False)
    out = highlight.align(lines, [middle])
    assert highlight.measure(lines, out) == (True, True)
    assert len(out) == 3 and out[1] == middle      # the given box stays; one box before it and one after
    assert abs(out[0][0] - _x_of(lines[0], "둘째")) < 1e-3 and abs(out[0][2] - lines[0]["bbox"][2]) < 0.01
    assert abs(out[2][0] - lines[2]["bbox"][0]) < 0.01 and abs(out[2][2] - _x_of(lines[2], "끝난다.", end=True)) < 1e-3
    # already on sentence boundaries: nothing is added
    whole = [lines[0]["bbox"], lines[1]["bbox"], lines[2]["bbox"], lines[3]["bbox"]]
    assert highlight.align(lines, whole) == whole


def test_a_highlight_does_not_grow_into_another_item_a_heading_the_page_before_or_the_next_column():
    from lb import highlight
    # a bullet line and a heading (a larger font) end a sentence that has no full stop
    lines = highlight.page_lines(_lines_page([(60, "• 첫 항목은 마침표 없이 이 줄 끝까지 길게 쓰여 있는 편임"),
                                              (60, "• 둘째 항목도 마침표 없이 이 줄 끝까지 길게 쓰여 있는 편임"),
                                              None,
                                              (60, "2. 결과 정리와 그 의미에 관한 아주 긴 제목 줄", 16),
                                              (60, "본문은 제목 바로 아래 줄에서 시작해 이 줄 끝까지 이어진다.")]))
    assert len(lines) == 4
    for i in (0, 1, 3):
        assert highlight.align(lines, [lines[i]["bbox"]]) == [lines[i]["bbox"]]
    # the first line of a page goes on from the page before: it stays where it is (a page is never crossed)
    lines = highlight.page_lines(_lines_page([(60, "앞쪽에서 이어진 문장의 뒷부분이 여기 첫 줄에 놓인 채로 쓰여"),
                                              (60, "둘째 줄에서 끝난다. 새 문장은 셋째 줄에서 시작한다고 본다.")]))
    out = highlight.align(lines, [lines[0]["bbox"]])
    assert out[0] == lines[0]["bbox"] and highlight.measure(lines, out) == (True, True)
    # two columns side by side: a sentence of the right column never takes in the left one
    import fitz
    page = fitz.open().new_page()
    for i, (left, right) in enumerate([("왼쪽 단의 글은 마침표 없이 끝까지 차 있고", "오른쪽 단의 문장은 이 줄 끝에서 시작해"),
                                       ("아래로도 계속 이어지는 채로 쓰여 있다", "아래 줄에서 끝난다. 다음 문장은 따로")]):
        page.insert_text((40, 100 + 18 * i), left, fontname="korea", fontsize=11)
        page.insert_text((320, 100 + 18 * i), right, fontname="korea", fontsize=11)
    lines = highlight.page_lines(page)
    second_right = next(ln for ln in lines if ln["text"].startswith("아래 줄"))
    out = highlight.align(lines, [second_right["bbox"]])
    assert len(out) >= 2 and all(box[0] >= 300 / page.rect.width for box in out)
    assert highlight.measure(lines, out)[0] is True


def test_sources_widen_the_highlight_but_s5_outlines_follow_the_cited_blocks(monkeypatch):
    from lb import highlight
    from server import chat
    page_lines = [{"bbox": [0.1, 0.1, 0.9, 0.12]}]
    seen = {}
    monkeypatch.setattr(chat, "_page_lines", lambda doc_id, page: page_lines)
    monkeypatch.setattr(chat, "_page_figures", lambda doc_id, page: ())
    monkeypatch.setattr(highlight, "align", lambda lines, rects: [[0.1, 0.05, 0.9, 0.07]] + rects)
    monkeypatch.setattr(chat.parse, "figures_near", lambda rects, figures, said: seen.setdefault("rects", rects) and [])
    chunk = {"id": 0, "page": 1, "text": "글", "rects": [[0.1, 0.1, 0.9, 0.12]], "blocks": ["글"]}
    monkeypatch.setattr(chat.index, "load", lambda doc_id: type("I", (), {"chunks": [chunk]})())
    res = {"retrieved": [{"doc_id": "d", "chunk_id": 0, "rerank": 0.9}],
           "citations": [{"n": 1, "rects": [[0.1, 0.1, 0.9, 0.12]]}]}
    out = chat._sources(res, {"d": "문서"})
    assert out[0]["rects"] == [[0.1, 0.05, 0.9, 0.07], [0.1, 0.1, 0.9, 0.12]]
    assert seen["rects"] == [[0.1, 0.1, 0.9, 0.12]]          # S5 looks at the cited blocks, not the widened boxes
    chunk["ocr"] = True                                       # no text layer to follow: the boxes stay
    assert chat._sources(res, {"d": "문서"})[0]["rects"] == [[0.1, 0.1, 0.9, 0.12]]


def test_ocr_pages_are_read_by_several_readers_and_come_out_in_page_order(tmp_path, monkeypatch):
    """Pages without a text layer go to up to OCR_PROCS reader processes at once; whatever the
    split, the chunks are the same and in page order. The reader here is a stand-in script that
    reports which image it read, so the test runs without the macOS reader."""
    import json
    import sys
    import fitz
    from lb import config, parse
    reader = tmp_path / "reader.py"
    reader.write_text(f"#!{sys.executable}\n"
                      "import json, os, sys, time\n"
                      "log = os.environ['READER_LOG']\n"
                      "open(log, 'a').write(f'start {time.time()}\\n')\n"
                      "time.sleep(0.3)\n"
                      "for p in sys.argv[1:]:\n"
                      "    n = os.path.basename(p).split('.')[0]\n"
                      "    print(json.dumps({'image': p, 'lines': [{'text': f'{n}쪽 그림 글자', 'box': [0.1, 0.1, 0.9, 0.2]}]}))\n"
                      "open(log, 'a').write(f'end {time.time()}\\n')\n")
    reader.chmod(0o755)
    doc = fitz.open()
    for i in range(9):
        page = doc.new_page()
        if i in (2, 6):   # two pages with a text layer among the scans
            page.insert_textbox(fitz.Rect(60, 80, 540, 200), f"{i}쪽은 글자 층이 있는 쪽이라 OCR 없이 그대로 읽는다.", fontname="korea", fontsize=14)
    path = tmp_path / "scans.pdf"
    doc.save(path)
    monkeypatch.setattr(config, "OCR", "auto")
    monkeypatch.setattr(config, "OCR_BIN", reader)
    out = {}
    for procs in (1, 4):
        log = tmp_path / f"reader-{procs}.log"
        monkeypatch.setenv("READER_LOG", str(log))
        monkeypatch.setattr(config, "OCR_PROCS", procs)
        out[procs] = parse.chunk_pdf(path)
        runs = log.read_text().split()
        starts = [float(t) for k, t in zip(runs[::2], runs[1::2]) if k == "start"]
        ends = [float(t) for k, t in zip(runs[::2], runs[1::2]) if k == "end"]
        if procs == 1:
            assert len(starts) == 1                          # all seven scans in one reader call
        else:
            assert len(starts) == 4 and min(ends) > max(starts)   # four readers, all running at once
    assert json.dumps(out[1], ensure_ascii=False) == json.dumps(out[4], ensure_ascii=False)
    chunks, n = out[4]
    assert n == 9 and [c["page"] for c in chunks] == list(range(1, 10))
    assert [bool(c.get("ocr")) for c in chunks] == [i not in (2, 6) for i in range(9)]
    assert chunks[0]["text"] == "0쪽 그림 글자" and chunks[8]["text"] == "8쪽 그림 글자"


def test_remote_embedding_sends_the_same_batches_up_to_four_at_once_and_keeps_their_order(monkeypatch):
    import threading
    import time
    from lb import config, models
    seen, flying, most = [], [0], [0]
    lock = threading.Lock()

    def post(url, body, key=None):
        with lock:
            flying[0] += 1
            most[0] = max(most[0], flying[0])
            seen.append(list(body["input"]))
        time.sleep(0.05)
        with lock:
            flying[0] -= 1
        # answer out of order, as an endpoint may
        return {"data": [{"index": i, "embedding": [float(len(t)), float(t[-1])]}
                         for i, t in reversed(list(enumerate(body["input"])))]}
    monkeypatch.setattr(config, "EMBED_URL", "http://embed.test")
    monkeypatch.setattr(models, "_post", post)
    texts = [f"문단{i:02d}" + "가" * (i % 5) + str(i % 10) for i in range(23)]
    progress = []
    vectors = models._embed_remote(texts, 3, on_batch=lambda done, total: progress.append((done, total)))
    assert sorted(seen) == sorted(texts[i:i + 3] for i in range(0, 23, 3))   # the same eight batches
    assert vectors == [[float(len(t)), float(t[-1])] for t in texts]        # each text keeps its own vector
    assert 1 < most[0] <= 4
    assert progress[-1] == (23, 23) and len(progress) == 8
