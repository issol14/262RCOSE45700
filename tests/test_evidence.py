import asyncio
from types import SimpleNamespace

from lb import config, evidence, generate, index, retrieve


def _chunk(number, page):
    text = f"원본 문단 {number}의 조건입니다."
    return {"id": number, "page": page, "text": text, "rects": [[0, 0, 1, 1]], "blocks": [text]}


def _source(doc_id, chunk, score=0.001):
    return {"doc_id": doc_id, "chunk": chunk, "rerank": score}


def test_recovery_uses_rewrite_to_find_candidates_but_reranks_original(monkeypatch):
    original_question = "2025년 기준 요율을 적용하면 얼마인가요?"
    search_query = "2025년 개정 요율 적용 산정 기준"
    chunks = [_chunk(0, 1), _chunk(1, 2), _chunk(2, 2), _chunk(3, 6)]

    async def rewrite(question, model):
        assert question == original_question
        assert model == "selected-model"
        return search_query

    def search(doc_id, query, mode, rerank_query):
        assert doc_id == "d1"
        assert query == search_query
        assert mode == "hybrid_rerank"
        assert rerank_query == original_question
        return [{"chunk": chunks[2], "rerank": 0.005}, {"chunk": chunks[1], "rerank": 0.002}]

    monkeypatch.setattr(generate, "rewrite", rewrite)
    monkeypatch.setattr(retrieve, "retrieve", search)
    monkeypatch.setattr(index, "load", lambda _: SimpleNamespace(chunks=chunks))
    passages = asyncio.run(evidence.recover(
        ["d1"], original_question, [_source("d1", chunks[1])], model="selected-model"))

    assert [passage["chunk"]["id"] for passage in passages] == [1, 2, 0]
    assert passages[2]["rerank"] is None
    citation = generate.parse_citations("앞 페이지의 조건입니다 [3].", passages)[0]
    assert (citation["doc_id"], citation["page"], citation["rects"]) == ("d1", 1, chunks[0]["rects"])


def test_expansion_keeps_document_provenance_and_caps_the_passage_count(monkeypatch):
    doc_chunks = {"a": [_chunk(0, 1), _chunk(1, 1)], "b": [_chunk(0, 5), _chunk(1, 6)]}
    monkeypatch.setattr(index, "load", lambda name: SimpleNamespace(chunks=doc_chunks[name]))
    monkeypatch.setattr(config, "TOP_CONTEXT", 2)
    original = [_source("a", doc_chunks["a"][0]), _source("b", doc_chunks["b"][0])]
    passages = evidence.expand(original)

    assert len(passages) == config.TOP_CONTEXT * 2
    assert [(p["doc_id"], p["chunk"]["page"], p["chunk"]["id"]) for p in passages] == [
        ("a", 1, 0), ("b", 5, 0), ("a", 1, 1), ("b", 6, 1)]


def test_recovery_skips_identical_rewrite_and_reads_neighbor(monkeypatch):
    chunks = [_chunk(0, 1), _chunk(1, 1)]

    async def rewrite(question, model):
        return f" {question} "

    def unexpected_search(*args, **kwargs):
        raise AssertionError("a repeated query need not perform retrieval again")

    monkeypatch.setattr(generate, "rewrite", rewrite)
    monkeypatch.setattr(retrieve, "retrieve", unexpected_search)
    monkeypatch.setattr(index, "load", lambda _: SimpleNamespace(chunks=chunks))
    result = asyncio.run(evidence.recover(["a"], "질문", [_source("a", chunks[0])]))

    assert [item["chunk"]["id"] for item in result] == [0, 1]
