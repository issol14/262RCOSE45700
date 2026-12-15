"""Whole-document requests use ordered sections and preserve original citations."""
import asyncio
import re
from types import SimpleNamespace

from lb import summarize


def _set_documents(monkeypatch, documents):
    def load(doc_id):
        return SimpleNamespace(chunks=[
            {"id": index, "page": index + 1, "text": text, "rects": []}
            for index, text in enumerate(documents[doc_id])
        ])
    monkeypatch.setattr(summarize.index, "load", load)


def test_summary_reads_each_attached_document_in_order(llm, monkeypatch):
    _set_documents(monkeypatch, {"first": ["도입", "앞 문서의 결론"], "second": ["뒤 문서의 사례"]})
    llm.reply = "앞 문서는 원리를 설명한다 [2]. 뒤 문서는 사례를 소개한다 [3]."
    result = asyncio.run(summarize.summarize(
        ["first", "second"], "첨부한 문서를 요약해줘", {"first": "원리", "second": "사례"}))
    prompt = llm.calls[0]["messages"][-1]["content"]
    assert prompt.index("도입") < prompt.index("앞 문서의 결론") < prompt.index("뒤 문서의 사례")
    assert "(원리, PDF 2쪽)" in prompt and "(사례, PDF 1쪽)" in prompt
    assert result["text"] == "앞 문서는 원리를 설명한다 [1]. 뒤 문서는 사례를 소개한다 [2]."
    assert [(citation["doc_id"], citation["page"]) for citation in result["citations"]] == [
        ("first", 2), ("second", 1)]


def test_summary_reduces_bounded_groups_and_cites_the_last_page(llm, monkeypatch):
    _set_documents(monkeypatch, {"long": [f"길이가 긴 구간 {n} " + "설명 " * 1200 for n in range(19)]})
    seen = []

    def reply(messages):
        system, prompt = (message["content"] for message in messages)
        refs = re.findall(r"\[(\d+)\]", prompt)
        if system == summarize.SECTION_SYSTEM:
            assert len(prompt.split("[요청]")[0]) <= summarize.SECTION_CHARS + len("[자료]\n\n\n")
            seen.extend(int(n) for n in refs)
            return f"구간 요약 [{refs[-1]}]."
        return f"앞부분 [{refs[0]}], 마지막 [{refs[-1]}]."

    llm.reply = reply
    result = asyncio.run(summarize.summarize(["long"], "전체 요약"))
    assert seen == list(range(1, 20))
    assert sum(call["messages"][0]["content"] == summarize.MERGE_SYSTEM for call in llm.calls) > 1
    assert result["citations"][-1]["page"] == 19
    assert result["text"].endswith("마지막 [2].")


def test_summary_does_not_promote_unknown_citations(llm, monkeypatch):
    _set_documents(monkeypatch, {"doc": ["원문에 있는 첫 장"]})
    llm.reply = "이 내용은 알 수 없다 [7]."
    result = asyncio.run(summarize.summarize(["doc"], "전체를 요약해줘"))
    assert result["abstained"] and not result["citations"] and not result["retrieved"]


def test_failed_synthesis_returns_valid_section_summaries(llm, monkeypatch):
    _set_documents(monkeypatch, {"doc": ["첫 구간 " * 1800, "다음 구간 " * 1800]})

    def reply(messages):
        system, prompt = (message["content"] for message in messages)
        if system == summarize.MERGE_SYSTEM:
            return "미확인"
        number = re.search(r"\[(\d+)\]", prompt)[1]
        return f"구간 {number}의 요지 [{number}]."

    llm.reply = reply
    result = asyncio.run(summarize.summarize(["doc"], "전체를 요약해줘"))
    assert not result["abstained"]
    assert {cite["page"] for cite in result["citations"]} == {1, 2}


def test_plain_summary_request_retries_missing_citations(llm, monkeypatch):
    _set_documents(monkeypatch, {"doc": ["첫 장의 목적", "마지막 장의 결론"]})
    responses = iter(["요점입니다.", "목적 [1]과 결론 [2]을 정리합니다."])
    llm.reply = lambda _: next(responses)
    result = asyncio.run(summarize.summarize(["doc"], "문서 요약해줘"))
    assert not result["abstained"]
    assert [c["page"] for c in result["citations"]] == [1, 2]


def test_the_summary_streams_while_written_and_a_failed_try_is_taken_back(llm, monkeypatch):
    _set_documents(monkeypatch, {"doc": ["첫 장의 목적", "마지막 장의 결론"]})
    responses = iter(["요점입니다.", "목적 [1]과 결론 [2]을 정리합니다."])
    llm.reply = lambda _: next(responses)
    drafts, discards = [], []

    async def draft(text):
        drafts.append(text)

    async def discard():
        discards.append(len(drafts))

    result = asyncio.run(summarize.summarize(["doc"], "문서 요약해줘", on_draft=draft, on_discard=discard))
    assert not result["abstained"] and result["text"] == "목적 [1]과 결론 [2]을 정리합니다."
    assert "".join(drafts) == "요점입니다." + result["text"] and discards == [2]   # the uncited try, taken back


def test_only_the_last_merge_of_a_long_summary_streams(llm, monkeypatch):
    _set_documents(monkeypatch, {"doc": ["첫 구간 " * 1800, "다음 구간 " * 1800]})

    def reply(messages):
        system, prompt = (message["content"] for message in messages)
        if system == summarize.MERGE_SYSTEM:
            return "두 구간을 합친 요지 [1][2]."
        number = re.search(r"\[(\d+)\]", prompt)[1]
        return f"구간 {number}의 요지 [{number}]."

    llm.reply = reply
    drafts, steps = [], []

    async def draft(text):
        drafts.append(text)

    async def step(key, label, detail, done):
        steps.append(key)

    result = asyncio.run(summarize.summarize(["doc"], "전체를 요약해줘", on_draft=draft, on_step=step))
    assert "".join(drafts) == "두 구간을 합친 요지 [1][2]." == result["text"]
    assert steps == ["summary", "merge"]
